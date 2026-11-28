#!/usr/bin/env bash
# Runs every offline test: Python backend/adapters/security, then overlay rendering logic under Node.
set -e; cd "$(dirname "$0")"
python3 test_all.py
if command -v node >/dev/null; then node overlay_dom_test.js; else echo "node not found: skipping overlay DOM test"; fi
