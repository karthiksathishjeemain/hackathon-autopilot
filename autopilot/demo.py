"""Demo agent: turn a built project into an uploaded, narrated demo video.

Pipeline: write narration + walkthrough -> synthesize voiceover -> record the
app walkthrough -> compose mp4 -> upload to YouTube (unlisted) -> return URL.
Each artifact is saved under data/demos/ so a failed run can be inspected.
"""

import logging
from pathlib import Path

from . import compose, config, narration, recorder, tts, uploader
from .models import HackathonBrief

log = logging.getLogger(__name__)


class DemoError(Exception):
    pass


async def make_and_upload(brief: HackathonBrief, workspace: Path, repo_url: str | None) -> dict:
    """Returns {'video_path': str, 'video_url': str, 'title': str}."""
    plan = narration.write_plan(brief, workspace)
    title = f"{plan.get('title_card', brief.title)} - {brief.title} demo"

    audio_path = config.DEMO_DIR / f"narration-{workspace.name}.mp3"
    audio_path, seconds = tts.synthesize(plan["narration"], audio_path)
    log.info("voiceover ready: %.1fs", seconds)

    silent_video = await recorder.record_demo(workspace, plan, seconds)
    final_video = compose.compose(silent_video, audio_path, seconds, plan.get("title_card", brief.title))

    description = _description(brief, plan, repo_url)
    video_url = await uploader.upload_unlisted(str(final_video), title, description)

    return {"video_path": str(final_video), "video_url": video_url, "title": title}


def _description(brief: HackathonBrief, plan: dict, repo_url: str | None) -> str:
    parts = [
        f"Demo for {brief.title}.",
        "",
        brief.theme_summary,
    ]
    if repo_url:
        parts += ["", f"Code: {repo_url}"]
    return "\n".join(parts)
