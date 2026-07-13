#!/bin/bash
# Daily digest entry point for launchd.
set -u
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"
mkdir -p logs
exec "$DIR/.venv/bin/python" digest.py >> "logs/digest-$(date +%Y%m%d).log" 2>&1
