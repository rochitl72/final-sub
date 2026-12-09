#!/usr/bin/env bash
# One-time: passwordless SSH to our server space, using a dedicated key (~/.ssh/id_dl_server) that is used for nothing else.
# You type the server password ONCE (to install the public key). Touches only your own ~/.ssh on both machines.
#   bash scripts/setup-ssh-key.sh
set -e
HOST="${DL_SSH_HOST:-rochit@10.24.6.128}"; PORT="${DL_SSH_PORT:-2202}"; KEY="$HOME/.ssh/id_dl_server"
mkdir -p ~/.ssh && chmod 700 ~/.ssh
[ -f "$KEY" ] || { ssh-keygen -t ed25519 -N "" -C "dl-server-$(whoami)@$(hostname -s)" -f "$KEY" >/dev/null && echo "  ✓ created key $KEY"; }
PUB="$(cat "$KEY.pub")"
echo "  … installing the public key on $HOST (enter the server password once)"
ssh -p "$PORT" -o PreferredAuthentications=password,keyboard-interactive -o PubkeyAuthentication=no "$HOST" \
  "umask 077; mkdir -p ~/.ssh; chmod 700 ~/.ssh; touch ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys; grep -qxF '$PUB' ~/.ssh/authorized_keys || echo '$PUB' >> ~/.ssh/authorized_keys; echo remote-ok"
# a named alias with keepalive so every script (and plain `ssh dl-server`) uses the key
if ! grep -q "^Host dl-server$" ~/.ssh/config 2>/dev/null; then
  cat >> ~/.ssh/config <<CFG

Host dl-server
  HostName ${HOST#*@}
  Port $PORT
  User ${HOST%@*}
  IdentityFile $KEY
  IdentitiesOnly yes
  ServerAliveInterval 15
  ServerAliveCountMax 4
CFG
  chmod 600 ~/.ssh/config; echo "  ✓ added 'Host dl-server' to ~/.ssh/config"
fi
if ssh -o BatchMode=yes -o ConnectTimeout=8 dl-server 'echo key-login-works; whoami' ; then
  echo "  ✓ passwordless login works: ssh dl-server"
else
  echo "  ✗ key login did not work (the server may ignore ~/.ssh/authorized_keys) — tell me this line" >&2; exit 1
fi
