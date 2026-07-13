#!/usr/bin/env python3
"""Run one full autopilot cycle. Used by launchd and for manual runs.

A lock file prevents overlapping cycles when a previous one is still going.
"""

import fcntl
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from autopilot import config  # noqa: E402
from autopilot.orchestrator import main  # noqa: E402

LOCK_FILE = config.DATA_DIR / "cycle.lock"

if __name__ == "__main__":
    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("another cycle is already running; exiting")
        sys.exit(0)
    main()
