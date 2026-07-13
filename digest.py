#!/usr/bin/env python3
"""Send the daily submission-queue digest (email + macOS banner)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from autopilot.digest import main  # noqa: E402

if __name__ == "__main__":
    main()
