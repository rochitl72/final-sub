#!/usr/bin/env bash
# Read-only feasibility check: can we run the chatbot on our own server space (rochit@10.24.6.128) and use key-based SSH?
# Touches only your own home folder; starts one throwaway test web server for ~15 seconds and stops it.
#   bash scripts/server-check.sh
SSH_HOST="${DL_SSH_HOST:-rochit@10.24.6.128}"; SSH_PORT="${DL_SSH_PORT:-2202}"; SERVER_IP="${SSH_HOST#*@}"
CTL="/tmp/dl-check-$$"
echo "== Mac side"
[ -f ~/.ssh/id_ed25519.pub ] && echo "  ssh key: present (~/.ssh/id_ed25519)" || echo "  ssh key: none yet (we create one in the next step)"
echo "== connecting (enter the server password once)"
ssh -p "$SSH_PORT" -o ControlMaster=yes -o ControlPath="$CTL" -o ControlPersist=120 -N -f "$SSH_HOST" || { echo "cannot connect"; exit 1; }
R(){ ssh -p "$SSH_PORT" -o ControlPath="$CTL" "$SSH_HOST" "$@"; }
R 'bash -s' <<'REMOTE'
ok(){ printf "  [OK]   %s\n" "$*"; }; no(){ printf "  [NO]   %s\n" "$*"; }; info(){ printf "  [info] %s\n" "$*"; }
echo "== who/where"; info "user=$(whoami) home=$HOME host=$(hostname)"; info "os=$(grep PRETTY_NAME /etc/os-release 2>/dev/null | cut -d= -f2)"
echo "== tools"
command -v python3 >/dev/null && ok "python3 $(python3 -V 2>&1)" || no "python3 missing"
python3 -c "import venv,sqlite3;print('x')" >/dev/null 2>&1 && ok "venv + sqlite3 modules" || no "python venv/sqlite3 module missing"
python3 -m pip --version >/dev/null 2>&1 && ok "pip available" || no "pip missing"
command -v tmux >/dev/null && ok "tmux" || info "no tmux (nohup works too)"
command -v systemctl >/dev/null && info "systemd present (user services: $(systemctl --user is-system-running 2>&1 | head -1))"
command -v node >/dev/null && info "node $(node -v) (not needed: we upload the built app)" || info "no node (fine: we upload the built app)"
echo "== persistence (does a background process survive logout?)"
if command -v loginctl >/dev/null; then L=$(loginctl show-user "$(whoami)" -p Linger 2>/dev/null); info "$L"; fi
echo "== space"; info "$(df -h "$HOME" | tail -1 | awk '{print "free " $4 " of " $2 " on " $6}')"; info "home usage: $(du -sh "$HOME" 2>/dev/null | cut -f1)"
echo "== existing deployment in YOUR folder"
[ -d "$HOME/drivelegal" ] && { ok "found ~/drivelegal"; ls "$HOME/drivelegal" | head -8 | sed 's/^/         /'; } || info "no ~/drivelegal yet"
echo "== can the server reach what the app needs?"
code=$(curl -s -o /dev/null -m 5 -w "%{http_code}" http://10.42.235.232:11434/api/tags 2>/dev/null); [ "$code" = 200 ] && ok "Ollama 10.42.235.232:11434 -> 200" || no "Ollama unreachable from server (code $code)"
m=$(curl -s -m 5 http://10.42.235.232:11434/api/tags 2>/dev/null | python3 -c "import sys,json;print(','.join(x['name'] for x in json.load(sys.stdin)['models']))" 2>/dev/null); info "models: ${m:-?}"
for u in /health /api/health /docs /; do c=$(curl -s -o /dev/null -m 4 -w "%{http_code}" "http://127.0.0.1:8001$u" 2>/dev/null); [ "$c" != "000" ] && { ok "translator 127.0.0.1:8001$u -> $c"; break; }; done
c=$(curl -s -o /dev/null -m 6 -w "%{http_code}" https://pypi.org/simple/fastapi/ 2>/dev/null); [ "$c" = 200 ] && ok "pip can reach PyPI" || no "no PyPI access (code $c) — we would upload wheels instead"
echo "== ports (only to see if free)"
for p in 8003 8004 8765; do (ss -ltn 2>/dev/null || netstat -ltn 2>/dev/null) | grep -q ":$p " && no "port $p is IN USE" || ok "port $p free"; done
echo "== ssh key login"
mkdir -p ~/.ssh; [ -f ~/.ssh/authorized_keys ] && info "authorized_keys has $(wc -l < ~/.ssh/authorized_keys) key(s)" || info "no authorized_keys yet"
info "permissions: ~/.ssh=$(stat -c %a ~/.ssh) (needs 700)"
REMOTE
echo "== is a server port reachable from this Mac? (15-second test server on 8765)"
R "nohup timeout 15 python3 -m http.server 8765 --bind 0.0.0.0 >/dev/null 2>&1 &" ; sleep 3
c=$(curl -s -o /dev/null -m 5 -w "%{http_code}" "http://$SERVER_IP:8765/" 2>/dev/null)
[ "$c" = 200 ] && echo "  [OK]   Mac can open http://$SERVER_IP:8765 directly (server ports are reachable on this network)" || echo "  [NO]   Mac cannot open http://$SERVER_IP:8765 (code $c) — a port may need the server team, or the tunnel stays the way in"
sleep 13; ssh -p "$SSH_PORT" -o ControlPath="$CTL" -O exit "$SSH_HOST" 2>/dev/null
echo; echo "Paste everything above back to me."
