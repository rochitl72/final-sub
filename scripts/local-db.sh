#!/usr/bin/env bash
# Put a local copy of the server's Postgres databases on THIS Mac, so the demo does not depend on the network for chats/accounts.
#   bash scripts/local-db.sh            copy server -> local (needs the tunnel up: bash scripts/start-demo.sh), then point .env at local
#   bash scripts/local-db.sh server     point .env back at the server database
# Passwords are generated here and written only to .env files (never printed, never committed).
set -e
cd "$(dirname "$0")/.."
ok(){ printf "  ✓ %s\n" "$*"; }; die(){ printf "  ✗ %s\n" "$*" >&2; exit 1; }
PORTAL_ENV=gov-portal/backend/.env

getv(){ grep -E "^$2=" "$1" 2>/dev/null | tail -1 | cut -d= -f2-; }
setv(){ f="$1"; k="$2"; v="$3"; touch "$f"; if grep -qE "^$k=" "$f"; then python3 - "$f" "$k" "$v" <<'PY'
import sys,re
f,k,v=sys.argv[1:4]; L=open(f).read().split("\n")
open(f,"w").write("\n".join(f"{k}={v}" if l.startswith(k+"=") else l for l in L))
PY
else printf '\n%s=%s\n' "$k" "$v" >> "$f"; fi; }

if [ "$1" = "server" ]; then
  for pair in ".env:DL_DATABASE_URL" "$PORTAL_ENV:DATABASE_URL"; do f=${pair%%:*}; k=${pair##*:}
    s=$(getv "$f" "${k}_SERVER"); [ -n "$s" ] && setv "$f" "$k" "$s" && ok "$f -> server database"; done
  exit 0
fi

echo "Local database copy"
command -v brew >/dev/null || die "Homebrew not found (https://brew.sh)"
if ! command -v pg_dump >/dev/null; then echo "  installing postgresql@16 (a few minutes)…"; brew install postgresql@16 >/dev/null; fi
PGBIN="$(brew --prefix postgresql@16 2>/dev/null)/bin"; [ -d "$PGBIN" ] && export PATH="$PGBIN:$PATH"
brew services list 2>/dev/null | grep -q "postgresql@16.*started" || brew services start postgresql@16 >/dev/null
for i in $(seq 1 20); do pg_isready -q -h 127.0.0.1 -p 5432 && break; sleep 1; done
pg_isready -q -h 127.0.0.1 -p 5432 || die "local Postgres did not start (brew services list)"
ok "local Postgres running on 5432"

copy(){  # $1 env-file  $2 key  $3 local db  $4 local user
  f="$1"; k="$2"; db="$3"; us="$4"
  cur=$(getv "$f" "$k"); srv=$(getv "$f" "${k}_SERVER")
  case "$cur" in *127.0.0.1:5432*|*localhost:5432*) : ;; *) [ -n "$cur" ] && setv "$f" "${k}_SERVER" "$cur" && srv="$cur";; esac
  [ -n "$srv" ] || { echo "  - $k not set in $f, skipped"; return; }
  pw=$(python3 -c "import secrets;print(secrets.token_urlsafe(18).replace('-','x').replace('_','y'))")
  existing=$(getv "$f" "${k}_LOCAL_PW"); [ -n "$existing" ] && pw="$existing"
  psql -h 127.0.0.1 -d postgres -v ON_ERROR_STOP=1 -q <<SQL
DO \$\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='$us') THEN CREATE ROLE $us LOGIN PASSWORD '$pw'; ELSE ALTER ROLE $us PASSWORD '$pw'; END IF; END \$\$;
SQL
  psql -h 127.0.0.1 -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$db'" | grep -q 1 || createdb -h 127.0.0.1 -O "$us" "$db"
  n=$(psql -h 127.0.0.1 -d "$db" -tAc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
  if [ "$n" = "0" ] || [ "$RELOAD" = 1 ]; then
    [ "$RELOAD" = 1 ] && psql -h 127.0.0.1 -d "$db" -q -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;" >/dev/null
    pg_dump --no-owner --no-privileges "$srv" 2>/tmp/pgdump.err | psql -h 127.0.0.1 -d "$db" -q -v ON_ERROR_STOP=1 >/dev/null \
      || { cat /tmp/pgdump.err >&2; die "copy failed for $db — is the tunnel up? (bash scripts/start-demo.sh)"; }
    ok "$db copied from the server"
  else ok "$db already has data (use RELOAD=1 to re-copy)"; fi
  psql -h 127.0.0.1 -d "$db" -q -c "GRANT ALL ON ALL TABLES IN SCHEMA public TO $us; GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO $us;" >/dev/null
  setv "$f" "${k}_LOCAL_PW" "$pw"
  enc=$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1],safe=''))" "$pw")
  setv "$f" "$k" "postgresql://$us:$enc@127.0.0.1:5432/$db"
  ok "$f now uses the local $db"
}
copy .env DL_DATABASE_URL drive_legal drive_legal_user
[ -f "$PORTAL_ENV" ] && copy "$PORTAL_ENV" DATABASE_URL data_audit_portal data_audit_user || true
echo; echo "Restart the demo:  bash scripts/start-demo.sh stop && bash scripts/start-demo.sh"
echo "Back to the server database any time:  bash scripts/local-db.sh server"
