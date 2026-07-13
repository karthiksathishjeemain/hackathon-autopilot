#!/usr/bin/env python3
"""Build a demo video for a built project LOCALLY (no YouTube upload).

Usage:
    .venv/bin/python make_demo.py            # first project that has a workspace
    .venv/bin/python make_demo.py <devpost-url>

Writes the finished mp4 under data/demos/ and records its path in the DB.
"""

import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from autopilot import compose, config, db, narration, recorder, tts  # noqa: E402
from autopilot.models import HackathonBrief  # noqa: E402

log = logging.getLogger(__name__)


def _pick_row(url: str | None) -> dict:
    if url:
        row = db.get(url.rstrip("/"))
        if not row:
            raise SystemExit(f"no hackathon found for {url}")
        return row
    for row in db.in_state("submitting", "submitted", "demoed", "demoing", "built", "paused"):
        if row.get("workspace_dir") and Path(row["workspace_dir"]).exists():
            return row
    raise SystemExit("no built project with a workspace found yet")


async def main() -> None:
    row = _pick_row(sys.argv[1] if len(sys.argv) > 1 else None)
    brief = HackathonBrief.model_validate(row["brief"])
    workspace = Path(row["workspace_dir"])
    print(f"Building demo for: {brief.title}\n  workspace: {workspace}")
    original_state = row["state"]
    db.set_state(row["url"], "demoing", failure_reason=None)

    try:
        plan = narration.write_plan(brief, workspace)
        print(f"  narration: {len(plan['narration'].split())} words, "
              f"{len(plan['walkthrough'])} walkthrough steps")

        audio_path = config.DEMO_DIR / f"narration-{workspace.name}.mp3"
        audio_path, seconds = tts.synthesize(plan["narration"], audio_path)
        print(f"  voiceover: {seconds:.1f}s -> {audio_path}")

        silent = await recorder.record_demo(workspace, plan, seconds)
        print(f"  recording: {silent}")

        final = compose.compose(silent, audio_path, seconds, plan.get("title_card", brief.title))
        db.set_state(row["url"], original_state, demo_video_path=str(final))
        print(f"\nDONE. Demo video saved locally at:\n  {final}")
        print("(Not uploaded to YouTube. Tell me when you want it posted.)")
    except Exception:
        db.set_state(row["url"], original_state)
        raise


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(main())
