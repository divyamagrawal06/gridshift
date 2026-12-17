#!/bin/bash
# Starts the runner, waits until it answers, then starts the WhatsApp bridge.
# If either one stops, the script exits so the container's restart policy brings both back.
set -u
cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-/venv/bin/python}"

"$PYTHON" local-bot/runner.py &
for _ in $(seq 1 60); do
  "$PYTHON" -c "import socket; socket.create_connection(('127.0.0.1', 8765), 1)" 2>/dev/null && break
  sleep 1
done

node local-bot/bridge.mjs &
wait -n
echo "A bot process stopped; exiting so it restarts."
exit 1
