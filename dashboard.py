#!/usr/bin/env python3
"""Launch the local dashboard: .venv/bin/python dashboard.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from autopilot.dashboard import main  # noqa: E402

if __name__ == "__main__":
    main()
