#!/usr/bin/env bash
# Keeps the app running inside a sandbox that has no init system: restarts it if it crashes.
# Run detached:  nohup ./deployment/supervise.sh >> data/app.log 2>&1 &
cd "$(dirname "$0")/.."
trap 'kill $CHILD 2>/dev/null; exit 0' TERM INT
while true; do
  ./deployment/start.sh & CHILD=$!
  wait $CHILD; echo "[supervise] app exited ($?); restarting in 3s" >&2; sleep 3
done
