#!/usr/bin/env python3
"""Resume paused/mid-flight hackathons immediately, skipping discovery.

Use this after clearing a blocker (e.g. you're now ready to solve a CAPTCHA):
    .venv/bin/python resume.py
"""

import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from autopilot import db  # noqa: E402
from autopilot.orchestrator import _advance  # noqa: E402


async def main() -> None:
    rows = db.in_state("paused", "building", "built", "demoing", "demoed", "submitting", "qualified")
    if not rows:
        print("nothing to resume")
        return
    summary: list[str] = []
    for row in rows:
        print(f"resuming: {row['title']} (state: {row['state']})")
        await _advance(row, summary)
    print("; ".join(summary) or "done")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(main())
