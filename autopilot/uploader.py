"""Upload the demo video to YouTube as Unlisted, via the logged-in browser session.

Consistent with the rest of the platform: a vision agent drives youtube.com using
the persistent Chrome profile (you log into Google once during setup). Returns the
watch URL to drop into the Devpost submission.
"""

import asyncio
import logging
import re

from browser_use import Agent

from . import config, live
from .browser import HumanNeeded, make_browser, make_llm

log = logging.getLogger(__name__)

_WATCH_RE = re.compile(r"https?://(?:www\.)?(?:youtube\.com/watch\?v=|youtu\.be/)[\w-]+")


class UploadError(Exception):
    pass


UPLOAD_TASK = """Upload a video to YouTube and set it to Unlisted.

The video file to upload is at this absolute path:
{path}

Steps:
1. Go to https://www.youtube.com/upload (you are already logged into Google in this browser).
2. Use the file chooser / "Select files" to upload the file at the exact path above.
3. Set the Title to: {title}
4. Set the Description to: {description}
5. When asked "Is this made for kids?", choose "No, it's not made for kids".
6. Continue through the steps (Details -> Video elements -> Checks -> Visibility).
7. On the Visibility step, choose "Unlisted" (NOT Private, NOT Public).
8. Click "Save"/"Done" to finish publishing.
9. Read and report the shareable video link (a https://youtu.be/... or
   https://www.youtube.com/watch?v=... URL). Report it as the final answer.

If you cannot attach the file through the browser file picker, or hit a verification
wall, report exactly 'HUMAN_NEEDED: <what is blocking you>'.
"""


async def upload_unlisted(video_path: str, title: str, description: str) -> str:
    browser = make_browser(headless=False)  # headed: file chooser is more reliable
    agent = Agent(
        task=UPLOAD_TASK.format(
            path=video_path, title=title[:90],
            description=description[:600],
        ),
        llm=make_llm(),
        browser=browser,
        use_vision=True,
        available_file_paths=[video_path],
    )
    streamer = asyncio.create_task(
        live.stream(browser, f"Uploading demo video to YouTube: {title[:50]}")
    )
    try:
        history = await agent.run(max_steps=config.MAX_AGENT_STEPS)
    finally:
        streamer.cancel()
        live.clear()
        try:
            await browser.kill()
        except Exception:
            pass

    final = history.final_result()
    text = final if isinstance(final, str) else str(final or "")
    if "HUMAN_NEEDED" in text:
        raise HumanNeeded(text.split("HUMAN_NEEDED:", 1)[-1].strip())
    m = _WATCH_RE.search(text)
    if not m:
        raise UploadError(f"could not find a YouTube URL in the result: {text[:200]}")
    url = m.group(0)
    log.info("uploaded demo video: %s", url)
    return url
