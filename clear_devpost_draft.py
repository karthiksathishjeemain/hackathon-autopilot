#!/usr/bin/env python3
"""Clear one existing Devpost draft so its form can be filled again on camera."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from autopilot.browser import run_browser_task  # noqa: E402


TASK = """
Go to {url}. Open the EXISTING project submission for this hackathon using
"Manage submission", "Edit project", or the equivalent. Do not create a second
draft and do not delete the existing draft.

Prepare the existing draft as a blank form for a recorded demonstration:
- Visit every editable submission step.
- Clear the project name, tagline, project story/description, repository URL,
  try-it-out URL, demo URL, video URL, and every other project text/link field.
- Remove all "Built with" technology tags.
- Clear optional prize/category/track selections where Devpost allows it.
- Remove optional media/thumbnail fields only if the form provides a normal
  Remove/Delete control.
- Keep registration, team membership, and account details intact.
- Save each step when needed so the blank state persists.

NEVER click final Submit/Publish, never delete the submission, never leave the
hackathon, and never change account/team identity. If Devpost refuses to save a
required field as blank, leave only the smallest neutral placeholder needed and
report that exact field. At the end, re-open the project overview/details pages
and verify the fields are blank, then report what was cleared.
"""


async def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: clear_devpost_draft.py <devpost-hackathon-url>")
    result = await run_browser_task(
        TASK.format(url=sys.argv[1].rstrip("/")),
        headless=False,
        max_steps=60,
        live_label="Clearing CockroachDB Devpost draft for demo recording",
    )
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
