#!/usr/bin/env bash
# Start MalikGPT Combined Chat. Safe to run again after a sandbox restart: settings, credentials and
# previously-connected platforms are restored from the SQLite database in MALIKCHAT_DATA_DIR.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f .env ]; then set -a; . ./.env; set +a; fi
mkdir -p "${MALIKCHAT_DATA_DIR:-./data}"
exec python3 run.py
