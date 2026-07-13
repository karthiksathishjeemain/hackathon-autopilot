"""Orchestrator: one full autonomous cycle of the loop.

discover -> qualify -> build -> publish -> demo -> 'ready', resuming any
hackathon a previous cycle left mid-flight. The cycle stops at 'ready' (fully
built and queued); the human-assisted CAPTCHA/submit step is batched separately
in submit_queue and reminded once a day via the digest. Failures notify the
user and never take down the cycle.
"""

import asyncio
import logging
from pathlib import Path

from . import builder, config, db, demo, rules_filter, scout
from .browser import HumanNeeded
from .models import HackathonBrief
from .notify import needs_human, notify

log = logging.getLogger(__name__)


async def run_cycle() -> str:
    cycle_id = db.start_cycle()
    summary: list[str] = []
    try:
        # 1. Discover new hackathons.
        try:
            new = await scout.discover()
            summary.append(f"discovered {new} new hackathon(s)")
        except HumanNeeded as e:
            needs_human("Devpost browsing blocked", str(e))
            summary.append(f"discovery blocked: {e}")
        except Exception as e:
            log.exception("discovery failed")
            summary.append(f"discovery failed: {e}")

        # 2. Qualify discovered hackathons.
        for row in db.in_state("discovered"):
            await _qualify(row, summary)

        # 3. Work the pipeline autonomously up to the CAPTCHA gate ('ready'),
        # bounded by MAX_BUILDS_PER_CYCLE. Paused rows are retried too.
        # Submission itself (which needs a human CAPTCHA) is NOT done here --
        # it is handled in batch by submit_queue, reminded via the daily digest.
        builds_done = 0
        resumable = db.in_state(
            "paused", "building", "built", "demoing", "demoed", "qualified"
        )
        for row in resumable:
            if builds_done >= config.MAX_BUILDS_PER_CYCLE:
                break
            if await _advance(row, summary):
                builds_done += 1
    finally:
        text = "; ".join(summary) or "nothing to do"
        db.finish_cycle(cycle_id, text)
        log.info("cycle done: %s", text)
    return "; ".join(summary)


async def _qualify(row: dict, summary: list[str]) -> None:
    url = row["url"]
    try:
        brief = await scout.read_brief(url)
    except HumanNeeded as e:
        db.set_state(url, "paused", failure_reason=str(e))
        needs_human(f"Reading rules for {row['title']}", str(e))
        return
    except Exception as e:
        log.exception("brief failed for %s", url)
        db.set_state(url, "failed", failure_reason=f"brief: {e}")
        return

    verdict = rules_filter.evaluate(brief)
    if verdict.qualified:
        db.set_state(url, "qualified", brief=brief.model_dump(),
                     deadline_utc=brief.deadline_utc)
        summary.append(f"qualified: {brief.title}")
    else:
        db.set_state(url, "skipped", brief=brief.model_dump(),
                     failure_reason="; ".join(verdict.reasons))
        log.info("skipped %s: %s", brief.title, verdict.reasons)


async def _advance(row: dict, summary: list[str]) -> bool:
    """Move one hackathon as far as possible. Returns True if a build ran."""
    url, state = row["url"], row["state"]
    brief = HackathonBrief.model_validate(row["brief"]) if row.get("brief") else None
    if brief is None:
        db.set_state(url, "failed", failure_reason="no brief stored")
        return False

    needs_demo = config.ENABLE_DEMO_VIDEO and brief.requires_video
    video_url = row.get("demo_video_url")

    # A paused hackathon resumes from the earliest stage whose artifact is missing.
    if state == "paused":
        if not row.get("workspace_dir"):
            state = "qualified"
        elif not row.get("repo_url"):
            state = "built"
        elif needs_demo and not video_url:
            state = "demoing"
        else:
            state = "ready"

    ran_build = False
    try:
        workspace = Path(row["workspace_dir"]) if row.get("workspace_dir") else None
        repo_url = row.get("repo_url")

        if state in ("qualified", "building"):
            db.set_state(url, "building")
            workspace = builder.build(brief)
            ran_build = True
            db.set_state(url, "built", workspace_dir=str(workspace))
            state = "built"

        if state == "built":
            repo_url = builder.publish(workspace)
            next_state = "demoing" if needs_demo else "ready"
            db.set_state(url, next_state, repo_url=repo_url)
            state = next_state

        if state in ("demoing", "demoed") and needs_demo and not video_url:
            db.set_state(url, "demoing")
            notify("Recording demo", f"{brief.title}: building narrated demo video…")
            result = await demo.make_and_upload(brief, workspace, repo_url)
            video_url = result["video_url"]
            db.set_state(url, "ready",
                         demo_video_url=video_url, demo_video_path=result["video_path"])
            summary.append(f"demo uploaded: {brief.title}")
            state = "ready"
        elif state in ("demoing", "demoed"):
            db.set_state(url, "ready")
            state = "ready"

        if state == "ready":
            # Fully built + published (+ demoed). Now queued for the batched,
            # human-assisted CAPTCHA/submit session -- not submitted here.
            db.set_state(url, "ready", failure_reason=None)
            summary.append(f"ready to submit: {brief.title}")

    except HumanNeeded as e:
        db.set_state(url, "paused", failure_reason=str(e))
        needs_human(brief.title, str(e))
        summary.append(f"paused (needs you): {brief.title}")
    except Exception as e:
        log.exception("pipeline failed for %s", url)
        retries = db.bump_retries(url)
        if retries > config.MAX_BUILD_RETRIES:
            db.set_state(url, "failed", failure_reason=str(e)[:500])
            needs_human(brief.title, f"Gave up after {retries} tries: {str(e)[:150]}")
            summary.append(f"failed: {brief.title}")
        else:
            summary.append(f"errored, will retry next cycle: {brief.title}")
    return ran_build


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not config.ANTHROPIC_API_KEY:
        raise SystemExit("ANTHROPIC_API_KEY missing -- copy .env.example to .env and fill it in")
    asyncio.run(run_cycle())


if __name__ == "__main__":
    main()
