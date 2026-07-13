#!/usr/bin/env python3
"""Clear the submission queue: fill/submit every 'ready' project (you solve CAPTCHAs).

Run this when the daily digest tells you submissions are waiting:
    .venv/bin/python submit_queue.py
A visible browser opens; solve each Devpost CAPTCHA when it appears.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from autopilot.submit_queue import main  # noqa: E402

if __name__ == "__main__":
    main()
