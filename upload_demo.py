#!/usr/bin/env python3
"""Post locally-built demo videos to YouTube (Unlisted) and save the links.

Usage:
    .venv/bin/python upload_demo.py              # upload every video not yet posted
    .venv/bin/python upload_demo.py <devpost-url>  # upload one specific project

A visible browser opens using your logged-in Google session (from setup_login.py).
On success the YouTube link is stored in the DB, appears on the dashboard, and is
used automatically in the Devpost submission.
"""

import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from autopilot import db, uploader  # noqa: E402
from autopilot.browser import HumanNeeded  # noqa: E402
from autopilot.models import HackathonBrief  # noqa: E402
from autopilot.notify import notify  # noqa: E402

log = logging.getLogger(__name__)

ALL_STATES = ("ready", "submitting", "submitted", "demoed", "demoing", "built", "paused")


def _pending(url: str | None) -> list[dict]:
    if url:
        row = db.get(url.rstrip("/"))
        if not row:
            raise SystemExit(f"no hackathon found for {url}")
        return [row]
    rows = []
    for row in db.in_state(*ALL_STATES):
        if row.get("demo_video_path") and not row.get("demo_video_url"):
            rows.append(row)
    return rows


async def main() -> None:
    rows = _pending(sys.argv[1] if len(sys.argv) > 1 else None)
    rows = [r for r in rows if Path(r["demo_video_path"]).exists()]
    if not rows:
        print("Nothing to upload: every built demo video already has a YouTube link.")
        return

    print(f"{len(rows)} demo video(s) to post to YouTube (Unlisted).")
    notify("Posting demo videos", f"{len(rows)} video(s) uploading to YouTube as Unlisted…")

    for row in rows:
        brief = HackathonBrief.model_validate(row["brief"])
        video = row["demo_video_path"]
        title = f"{Path(row['workspace_dir']).name if row.get('workspace_dir') else 'Project'}" \
                f" - {brief.title} demo"
        description = "\n".join(
            p for p in (
                f"Demo for {brief.title}.",
                "",
                brief.theme_summary,
                "",
                f"Code: {row['repo_url']}" if row.get("repo_url") else "",
            ) if p is not None
        )
        print(f"\nUploading: {brief.title}\n  file: {video}")
        try:
            watch_url = await uploader.upload_unlisted(video, title, description)
        except HumanNeeded as e:
            print(f"  NEEDS YOU: {e}")
            print("  (Log into YouTube in the open window, then re-run this script.)")
            notify("YouTube upload needs you", str(e)[:120])
            continue
        except Exception as e:
            log.exception("upload failed")
            print(f"  FAILED: {e}")
            continue

        db.set_state(row["url"], row["state"], demo_video_url=watch_url)
        print(f"  DONE: {watch_url}")
        notify("Demo video posted", f"{brief.title}: {watch_url}")

    print("\nAll done. Links are saved and will be used in the Devpost submissions.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(main())
