#!/usr/bin/env bash
# One command to bring the whole demo up on this Mac. Fails loudly, naming the single thing that is wrong.
#   bash scripts/start-demo.sh          start everything
#   bash scripts/start-demo.sh stop     stop what this script started
# Needs: .env (see .env.example), Postgres running if DL_DATABASE_URL is set, ssh access to the org server.
cd "$(dirname "$0")/.."
ROOT="$PWD"; RUN="$ROOT/.run"; mkdir -p "$RUN"
SSH_HOST="${DL_SSH_HOST:-rochit@10.24.6.128}"; SSH_PORT="${DL_SSH_PORT:-2202}"
OLLAMA_HOST_IP="${DL_OLLAMA_HOST:-10.42.235.232}"
ok(){ printf "  ✓ %s\n" "$*"; }; die(){ printf "  ✗ %s\n" "$*" >&2; exit 1; }

if [ "$1" = "stop" ]; then
  for f in tunnel api portal; do [ -f "$RUN/$f.pid" ] && kill "$(cat "$RUN/$f.pid")" 2>/dev/null && rm -f "$RUN/$f.pid" && echo "stopped $f"; done
  # servers started by hand (no pid file) are stopped too, by port
  for port in 8003 8004; do pids=$(lsof -ti :$port 2>/dev/null); [ -n "$pids" ] && kill $pids 2>/dev/null && echo "stopped whatever was on :$port"; done
  exit 0
fi

echo "DriveLegal demo"
[ -f .env ] || die ".env missing — cp .env.example .env and fill DL_TRANSLATOR_USER / PASSWORD"
set -a; . ./.env; set +a
[ -n "$DL_TRANSLATOR_USER" ] || die "DL_TRANSLATOR_USER empty in .env"
[ -f data/drivelegal.db ] || die "data/drivelegal.db (law graph) missing"
ok ".env + law graph"

# 2. Tunnel to the org server: Ollama + translator through one ssh
up(){ curl -fsS -m 4 "$1" >/dev/null 2>&1; }
tr_up(){ up http://127.0.0.1:8001/health || up http://127.0.0.1:8001/docs || up http://127.0.0.1:8001/; }
# curl -f fails on a 404, so the translator is "up" if ANY of its common pages answers
tr_any(){ for u in /health /docs /; do c=$(curl -s -o /dev/null -m 4 -w "%{http_code}" "http://127.0.0.1:8001$u"); [ "$c" != "000" ] && return 0; done; return 1; }
pg_fwd_needed(){ case "$DL_DATABASE_URL" in *:5433/*) return 0;; *) return 1;; esac; }
pg_port_ok(){ ! pg_fwd_needed || (exec 3<>/dev/tcp/127.0.0.1/5433) 2>/dev/null; }
if ! up http://127.0.0.1:11435/api/tags || ! tr_any || ! pg_port_ok; then
  [ -f "$RUN/tunnel.pid" ] && kill "$(cat "$RUN/tunnel.pid")" 2>/dev/null
  ssh -p "$SSH_PORT" -N -f -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=4 \
      -L 11435:$OLLAMA_HOST_IP:11434 -L 8001:localhost:8001 -L 5433:localhost:5432 "$SSH_HOST" \
    || die "ssh tunnel failed — are you on the office network/VPN? ($SSH_HOST:$SSH_PORT)"
  pgrep -f "ssh -p $SSH_PORT -N -f" | head -1 > "$RUN/tunnel.pid"
  sleep 2
fi
up http://127.0.0.1:11435/api/tags && ok "Ollama via tunnel" || die "Ollama not answering on 127.0.0.1:11435 through the tunnel"
if tr_any; then ok "Translator via tunnel"
else printf "  ! translator not answering on :8001 — chat works in English, translation off\n"; fi

# 2b. Postgres (only if configured)
if [ -n "$DL_DATABASE_URL" ]; then
  python3 - <<'PY' || die "Postgres not reachable at DL_DATABASE_URL — start it (brew services start postgresql@16) or unset DL_DATABASE_URL to use SQLite"
import os,sys,psycopg2
c=psycopg2.connect(os.environ["DL_DATABASE_URL"],connect_timeout=4); c.close()
PY
  ok "Postgres reachable"
else ok "SQLite chat store (DL_DATABASE_URL unset)"; fi

# 3. Chatbot backend (serves the built PWA at /)
[ -f apps/pwa/dist/sw.js ] || die "PWA not built — run: (cd apps/pwa && npm install && npm run build)"
if up http://127.0.0.1:8003/api/health; then ok "Chatbot already up"; else
  (cd backend && nohup python3 -m uvicorn api:app --host 127.0.0.1 --port 8003 > "$RUN/api.log" 2>&1 & echo $! > "$RUN/api.pid")
  for i in $(seq 1 30); do up http://127.0.0.1:8003/api/health && break; sleep 1; done
  up http://127.0.0.1:8003/api/health && ok "Chatbot backend" || die "Chatbot did not start — see $RUN/api.log"
fi

# 4. Data-entry portal (optional: runs when it has a database configured)
PORTAL_DB="${DL_PORTAL_DATABASE_URL:-}"
if [ -d gov-portal/backend ] && { [ -n "$PORTAL_DB" ] || [ -f gov-portal/backend/config/db.config.local ] || [ -f gov-portal/backend/.env ]; }; then
  if [ ! -f gov-portal/frontend/dist/index.html ] || [ "$REBUILD_PORTAL" = 1 ]; then
    (cd gov-portal/frontend && VITE_SHOW_DEMO_ACCOUNTS="${PORTAL_SHOW_DEMO:-false}" npm run build >/dev/null 2>&1) && ok "Portal UI built" || printf "  ! portal UI build failed (cd gov-portal/frontend && npm install && npm run build)\n"
  fi
  if up http://127.0.0.1:8004/api/health; then ok "Portal already up"; else
    (cd gov-portal/backend && ${PORTAL_DB:+DATABASE_URL="$PORTAL_DB"} nohup python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8004 > "$RUN/portal.log" 2>&1 & echo $! > "$RUN/portal.pid")
    sleep 4; up http://127.0.0.1:8004/api/health && ok "Portal" || printf "  ! portal not healthy — see $RUN/portal.log\n"
  fi
  PORTAL_URL="Portal:    http://127.0.0.1:8004"
fi

echo; echo "Chatbot:  http://127.0.0.1:8003"; [ -n "$PORTAL_URL" ] && echo "$PORTAL_URL"; echo "Stop:     bash scripts/start-demo.sh stop"
