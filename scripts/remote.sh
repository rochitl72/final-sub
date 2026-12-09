#!/usr/bin/env bash
# Run the chatbot + portal ON OUR SERVER SPACE (~/dl-live, your user only) and reach them from this Mac through ONE auto-reconnecting tunnel.
# Ollama and the translator are then used by the server directly — no AI/translator tunnel on the Mac any more.
#   bash scripts/remote.sh deploy     upload + (re)start on the server   (never touches ~/drivelegal, the old app)
#   bash scripts/remote.sh start      open the keep-alive tunnel   -> http://127.0.0.1:8013 (chatbot) / :8014 (portal)
#   bash scripts/remote.sh stop       close the tunnel (server apps keep running)
#   bash scripts/remote.sh autostart  restart the server apps by themselves after a reboot or crash (your own cron entries; autostart-off removes them)
#   bash scripts/remote.sh drill     simulate a network drop (kills only the tunnel process; the keeper must bring it back in ~3s)
#   bash scripts/remote.sh status | logs | server-stop
set -e
export COPYFILE_DISABLE=1      # macOS tar: no ._ metadata files
cd "$(dirname "$0")/.."
ROOT="$PWD"; RUN="$ROOT/.run"; mkdir -p "$RUN"
SSH_T="dl-server"; REMOTE_DIR="dl-live"; CHAT_PORT=8013; PORTAL_PORT=8014
ok(){ printf "  ✓ %s\n" "$*"; }; die(){ printf "  ✗ %s\n" "$*" >&2; exit 1; }
S(){ ssh -o BatchMode=yes -o ConnectTimeout=10 "$SSH_T" "$@"; }
need_key(){ ssh -o BatchMode=yes -o ConnectTimeout=8 "$SSH_T" true 2>/dev/null || die "no passwordless login yet — run: bash scripts/setup-ssh-key.sh"; }

case "${1:-}" in
deploy)
  need_key
  echo "Deploy to the server ($REMOTE_DIR in your home)"
  bash scripts/build_repos.sh > "$RUN/build_repos.log" 2>&1 || { tail -8 "$RUN/build_repos.log" >&2; die "could not assemble repos/ — see the lines above"; }
  if [ ! -f apps/pwa/dist/sw.js ] || [ -n "$(find apps/pwa/src apps/pwa/index.html -newer apps/pwa/dist/sw.js -type f | head -1)" ]; then
    (cd apps/pwa && { [ -d node_modules ] || npm install --silent; } && npm run build >/dev/null 2>&1) || die "PWA build failed"; ok "PWA built"; fi
  [ -f gov-portal/frontend/dist/index.html ] || (cd gov-portal/frontend && VITE_SHOW_DEMO_ACCOUNTS="${PORTAL_SHOW_DEMO:-false}" npm run build >/dev/null 2>&1) || true
  S "mkdir -p ~/$REMOTE_DIR/app ~/$REMOTE_DIR/portal ~/$REMOTE_DIR/.run"
  # code only: never the databases, .env files or caches (tar over ssh: no rsync needed on the server)
  EXC=(--exclude=__pycache__ --exclude='*.pyc' --exclude=.env --exclude='.env.*' --exclude='config/db.config.local' --exclude='data/*.db' --exclude='data/*.db-*' --exclude=.session_secret --exclude=node_modules)
  tar -czf - "${EXC[@]}" -C repos/dl-be . | S "tar --warning=no-unknown-keyword -xzf - -C ~/$REMOTE_DIR/app/ && mkdir -p ~/$REMOTE_DIR/app/data"
  mkdir -p /tmp/dl-front && rm -rf /tmp/dl-front/* && mkdir -p /tmp/dl-front/frontend && cp -R apps/pwa/dist /tmp/dl-front/frontend/dist
  tar -czf - -C /tmp/dl-front . | S "mkdir -p ~/$REMOTE_DIR/frontend && tar --warning=no-unknown-keyword -xzf - -C ~/$REMOTE_DIR/"
  ok "chatbot code + built app uploaded"
  mkdir -p /tmp/dl-pfront && rm -rf /tmp/dl-pfront/* && mkdir -p /tmp/dl-pfront/frontend && [ -d gov-portal/frontend/dist ] && cp -R gov-portal/frontend/dist /tmp/dl-pfront/frontend/dist
  tar -czf - "${EXC[@]}" -C repos/dep-be . | S "mkdir -p ~/$REMOTE_DIR/portal/backend && tar --warning=no-unknown-keyword -xzf - -C ~/$REMOTE_DIR/portal/backend/ && mkdir -p ~/$REMOTE_DIR/portal/backend/data"
  tar -czf - -C /tmp/dl-pfront . | S "tar --warning=no-unknown-keyword -xzf - -C ~/$REMOTE_DIR/portal/"
  ok "portal code + built UI uploaded"
  S "bash -s" <<'REMOTE'
set -e
D=$HOME/dl-live; cd $D
# python env: reuse the old app's venv read-only if it has what we need, else make our own
PY=""
for cand in "$HOME/drivelegal/venv-main/bin/python" "$D/venv/bin/python"; do
  [ -x "$cand" ] && "$cand" -c "import fastapi,uvicorn,httpx,jose,dotenv,multipart,jwt" 2>/dev/null && { PY="$cand"; break; }
done
if [ -z "$PY" ]; then
  python3 -m venv $D/venv && $D/venv/bin/python -m ensurepip -U >/dev/null 2>&1 || true
  grep -viE "^psycopg2" $D/app/requirements.txt > $D/req.txt; grep -viE "^psycopg2" $D/portal/backend/requirements.txt >> $D/req.txt
  $D/venv/bin/python -m pip install -q -r $D/req.txt && PY=$D/venv/bin/python
fi
[ -n "$PY" ] || { echo "no usable python env"; exit 1; }
echo "python: $PY"
# settings: secrets are generated here; translator login is copied from the old app's .env on THIS server (never printed)
if [ ! -f $D/app/.env ]; then
  { echo "LLM_PROVIDER=ollama"; echo "OLLAMA_URL=http://10.42.235.232:11434"; echo "OLLAMA_MODEL=llama3.1:8b"
    echo "DL_TRANSLATOR_URL=http://127.0.0.1:8001"
    grep -hE "^DL_TRANSLATOR_(USER|PASSWORD)=" $HOME/drivelegal/app/.env 2>/dev/null || echo "# DL_TRANSLATOR_USER= / DL_TRANSLATOR_PASSWORD= : fill in"
    echo "JWT_SECRET=$($PY -c 'import secrets;print(secrets.token_hex(32))')"; echo "SESSION_SECRET=$($PY -c 'import secrets;print(secrets.token_hex(32))')"; } > $D/app/.env
  chmod 600 $D/app/.env; echo "created app/.env"
fi
if [ ! -f $D/portal/backend/.env ]; then
  echo "GOV_PORTAL_JWT_SECRET=$($PY -c 'import secrets;print(secrets.token_hex(32))')" > $D/portal/backend/.env; chmod 600 $D/portal/backend/.env
fi
pid_on_port(){ ss -ltnp "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2; }
for p in 8013 8014; do
  pid=$(pid_on_port $p)
  if [ -n "$pid" ]; then
    case "$(readlink /proc/$pid/cwd 2>/dev/null)" in
      $D/*) kill "$pid" 2>/dev/null; for i in 1 2 3 4 5 6; do [ -z "$(pid_on_port $p)" ] && break; sleep 1; done; echo "restarted our previous app on :$p" ;;
      *) echo "port $p is used by a process that is NOT ours (pid $pid) — not touching it"; exit 1 ;;
    esac
  fi
done
# one idempotent launcher: starts whichever app is not listening. Used by deploy AND by cron (autostart).
echo "$PY" > $D/.python
cat > $D/start.sh <<'EOS'
#!/usr/bin/env bash
# starts the chatbot (:8013) and portal (:8014) if they are not already listening. .env parsed by python-dotenv.
D=$HOME/dl-live; PY=$(cat $D/.python)
pid_on_port(){ ss -ltnp "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2; }
launch(){ [ -n "$(pid_on_port $1)" ] && return 0
  ( cd "$2" && exec setsid nohup "$PY" -c "from dotenv import load_dotenv; load_dotenv('.env'); import uvicorn; uvicorn.run('$3', host='127.0.0.1', port=$1)" > "$D/.run/$4.log" 2>&1 < /dev/null ) & }
mkdir -p $D/.run
launch 8013 $D/app api:app chat
launch 8014 $D/portal/backend app.main:app portal
EOS
chmod +x $D/start.sh
bash $D/start.sh
for i in $(seq 1 25); do curl -fs -m 3 http://127.0.0.1:8013/api/health >/dev/null 2>&1 && break; sleep 1; done; sleep 8
curl -fs -m 3 http://127.0.0.1:8013/api/health | python3 -c "import sys,json;h=json.load(sys.stdin);print('chatbot health: llm_ok=%s translator_ok=%s model=%s'%(h.get('llm_ok'),h.get('translator_ok'),h.get('model')))" || { echo "chatbot did not start — tail of log:"; tail -15 $D/.run/chat.log; exit 1; }
curl -fs -m 3 http://127.0.0.1:8014/api/health >/dev/null && echo "portal healthy" || { echo "portal did not start:"; tail -10 $D/.run/portal.log; }
REMOTE
  ok "running on the server (ports $CHAT_PORT / $PORTAL_PORT, loopback only). Now: bash scripts/remote.sh start" ;;
start)
  need_key
  if [ -f "$RUN/keeper.pid" ] && kill -0 "$(cat "$RUN/keeper.pid")" 2>/dev/null; then ok "tunnel keeper already running"; else
    nohup bash -c "while true; do ssh -N -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -L $CHAT_PORT:127.0.0.1:$CHAT_PORT -L $PORTAL_PORT:127.0.0.1:$PORTAL_PORT $SSH_T; echo \"\$(date +%T) tunnel dropped, reconnecting in 3s\"; sleep 3; done" > "$RUN/keeper.log" 2>&1 &
    echo $! > "$RUN/keeper.pid"; sleep 3; ok "tunnel keeper started (reconnects by itself)"; fi
  curl -fsS -m 5 http://127.0.0.1:$CHAT_PORT/api/health >/dev/null 2>&1 && ok "Chatbot  http://127.0.0.1:$CHAT_PORT" || printf "  ! chatbot not answering yet — bash scripts/remote.sh status\n"
  curl -fsS -m 5 http://127.0.0.1:$PORTAL_PORT/api/health >/dev/null 2>&1 && ok "Portal   http://127.0.0.1:$PORTAL_PORT" || true ;;
stop)
  [ -f "$RUN/keeper.pid" ] && { pkill -P "$(cat "$RUN/keeper.pid")" 2>/dev/null; kill "$(cat "$RUN/keeper.pid")" 2>/dev/null; rm -f "$RUN/keeper.pid"; ok "tunnel closed"; } || echo "tunnel was not running" ;;
autostart)
  need_key
  S 'command -v crontab >/dev/null 2>&1 || { echo "  ✗ no crontab on the server — ask the server team for a systemd service (see runbook)"; exit 3; }
     (crontab -l 2>/dev/null | grep -v "dl-live/start.sh"; echo "@reboot sleep 20 && bash $HOME/dl-live/start.sh"; echo "*/3 * * * * bash $HOME/dl-live/start.sh") | crontab - && echo "  ✓ installed in YOUR crontab:" && crontab -l | grep dl-live
     pgrep -x cron >/dev/null 2>&1 || pgrep -x crond >/dev/null 2>&1 && echo "  ✓ cron daemon is running" || echo "  ! cron daemon not seen running — entries are saved but will not fire until it runs"' ;;
autostart-off)
  need_key; S '(crontab -l 2>/dev/null | grep -v "dl-live/start.sh") | crontab - && echo "  ✓ removed"' ;;
drill)
  [ -f "$RUN/keeper.pid" ] && kill -0 "$(cat "$RUN/keeper.pid")" 2>/dev/null || die "keeper not running — bash scripts/remote.sh start"
  pkill -P "$(cat "$RUN/keeper.pid")" ssh && ok "tunnel process killed — watch it come back:" || die "no tunnel process found"
  for i in $(seq 1 15); do sleep 1; curl -fsS -m 2 http://127.0.0.1:$CHAT_PORT/api/health >/dev/null 2>&1 && { ok "chatbot reachable again after ~${i}s (automatic reconnect)"; exit 0; }; done
  die "did not come back within 15s — see $RUN/keeper.log" ;;
status)
  need_key
  [ -f "$RUN/keeper.pid" ] && kill -0 "$(cat "$RUN/keeper.pid")" 2>/dev/null && ok "tunnel keeper running" || echo "  - tunnel keeper not running"
  S 'for p in 8013 8014; do pid=$(ss -ltnp "sport = :$p" 2>/dev/null | grep -o "pid=[0-9]*" | head -1 | cut -d= -f2); [ -n "$pid" ] && echo "  ✓ server app on :$p running (pid $pid)" || echo "  ✗ server app on :$p not running"; done; curl -fs -m 4 http://127.0.0.1:8013/api/health | python3 -c "import sys,json;h=json.load(sys.stdin);print(\"  health: llm_ok=%s translator_ok=%s model=%s\"%(h.get(\"llm_ok\"),h.get(\"translator_ok\"),h.get(\"model\")))" 2>/dev/null || true' ;;
logs)
  need_key; S 'tail -40 ~/dl-live/.run/chat.log; echo ----; tail -15 ~/dl-live/.run/portal.log' ;;
server-stop)
  need_key; S 'for p in 8013 8014; do pid=$(ss -ltnp "sport = :$p" 2>/dev/null | grep -o "pid=[0-9]*" | head -1 | cut -d= -f2); [ -n "$pid" ] && case "$(readlink /proc/$pid/cwd)" in $HOME/dl-live/*) kill $pid && echo "stopped :$p";; *) echo ":$p is not ours — left alone";; esac; done' ;;
*) sed -n 2,9p "$0" ;;
esac
