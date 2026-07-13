#!/bin/bash
# Entry point used by launchd. Logs each cycle to logs/cycle-<date>.log
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"
mkdir -p logs
exec "$DIR/.venv/bin/python" run.py >> "logs/cycle-$(date +%Y%m%d).log" 2>&1
