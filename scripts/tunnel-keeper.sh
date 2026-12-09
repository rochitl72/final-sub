#!/usr/bin/env bash
# Keeps ONE ssh tunnel to the server alive and acts as a watchdog:
#  - tunnel dropped            -> reconnect after 3s
#  - chatbot/portal not answering through a healthy tunnel (crash, server restart) -> run ~/dl-live/start.sh on the server
# Started and stopped by:  bash scripts/remote.sh start | stop
CHAT=${CHAT_PORT:-8013}; PORTAL=${PORTAL_PORT:-8014}; HOST=${SSH_T:-dl-server}
ts(){ date +%T; }
while true; do
  ssh -N -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 \
      -L $CHAT:127.0.0.1:$CHAT -L $PORTAL:127.0.0.1:$PORTAL $HOST &
  TP=$!
  sleep 4; bad=0
  while kill -0 $TP 2>/dev/null; do
    if curl -fs -m 4 http://127.0.0.1:$CHAT/api/health >/dev/null 2>&1 && curl -fs -m 4 http://127.0.0.1:$PORTAL/api/health >/dev/null 2>&1; then bad=0
    else
      bad=$((bad+1))
      if [ $bad -ge 2 ]; then
        echo "$(ts) apps not answering through the tunnel - starting them on the server"
        ssh -o BatchMode=yes -o ConnectTimeout=8 $HOST 'bash $HOME/dl-live/start.sh' >/dev/null 2>&1 && echo "$(ts) start.sh ran" || echo "$(ts) could not run start.sh"
        bad=0; sleep 10
      fi
    fi
    sleep 10
  done
  echo "$(ts) tunnel dropped, reconnecting in 3s"; sleep 3
done
