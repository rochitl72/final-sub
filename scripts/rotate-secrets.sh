#!/usr/bin/env bash
# Replace the app's own signing secrets with fresh random ones (values never printed). Existing logins/sessions stop working.
#   bash scripts/rotate-secrets.sh
# NOT touched (belong to someone else, rotate them where they live): the Postgres password on the server, the translator password.
set -e; cd "$(dirname "$0")/.."
rot(){ f="$1"; k="$2"; [ -f "$f" ] || return 0; grep -qE "^$k=" "$f" || return 0
  python3 - "$f" "$k" <<'PY'
import sys,secrets
f,k=sys.argv[1:3]; v=secrets.token_hex(32)
L=open(f).read().split("\n"); open(f,"w").write("\n".join(f"{k}={v}" if l.startswith(k+"=") else l for l in L))
PY
  printf "  ✓ %s: %s rotated\n" "$f" "$k"; }
rot .env JWT_SECRET; rot .env SESSION_SECRET; rot gov-portal/backend/.env GOV_PORTAL_JWT_SECRET
rm -f backend/data/.session_secret 2>/dev/null || true
echo "Restart: bash scripts/start-demo.sh stop && bash scripts/start-demo.sh"
