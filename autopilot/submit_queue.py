"""Batched, human-assisted submission session.

Processes every hackathon in the 'ready' queue one after another in a visible
browser. For each, you solve the one Devpost CAPTCHA in the window; the agent
fills and (unless DRY_RUN) submits the form, then moves to the next. This is the
only step that needs you -- run it once a day when the digest pings you.
"""

import logging
from pathlib import Path

from . import config, db, submitter
from .browser import HumanNeeded
from .models import HackathonBrief
from .notify import notify

log = logging.getLogger(__name__)


def pending() -> list[dict]:
    """Projects fully built and queued, waiting for a CAPTCHA/submit.

    In live mode, dry-run drafts ('submitting') are picked up too so they get
    finally submitted once you flip DRY_RUN=false.
    """
    if config.DRY_RUN:
        return db.in_state("ready")
    return db.in_state("ready", "submitting")


async def process_all() -> list[str]:
    rows = pending()
    if not rows:
        log.info("submission queue empty")
        return []

    results: list[str] = []
    notify(
        "Clearing submission queue",
        f"{len(rows)} project(s) to submit. Solve each CAPTCHA in the window when it appears.",
    )
    for row in rows:
        results.append(await _submit_one(row))
    return results


async def _submit_one(row: dict) -> str:
    url = row["url"]
    brief = HackathonBrief.model_validate(row["brief"])
    workspace = Path(row["workspace_dir"])
    meta = submitter.project_meta_from_workspace(workspace, brief)
    if "video_url" not in meta:
        meta["video_url"] = row.get("demo_video_url") or ""

    try:
        confirmation, proof = await submitter.submit(brief, row.get("repo_url"), meta)
    except HumanNeeded as e:
        # CAPTCHA not solved in time -- leave it queued for the next session.
        db.set_state(url, "ready", failure_reason=f"awaiting CAPTCHA: {e}")
        log.info("still queued (CAPTCHA not cleared): %s", brief.title)
        return f"still queued: {brief.title}"
    except Exception as e:
        log.exception("submit failed for %s", url)
        db.set_state(url, "ready", failure_reason=f"submit error: {str(e)[:200]}")
        return f"errored (stays queued): {brief.title}"

    if config.DRY_RUN:
        db.set_state(url, "submitting", proof_screenshot=proof, failure_reason=None)
        notify("Dry run: draft filled", f"{brief.title}: draft saved, not submitted.")
        return f"dry-run drafted: {brief.title}"

    db.set_state(url, "submitted", proof_screenshot=proof, failure_reason=None)
    notify("Submitted!", f"{brief.title} submitted. {confirmation[:100]}")
    return f"submitted: {brief.title}"


def main() -> None:
    import asyncio

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    results = asyncio.run(process_all())
    print("\n".join(results) if results else "Submission queue is empty.")


if __name__ == "__main__":
    main()
