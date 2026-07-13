"""Live view: streams the browser agent's screen to the dashboard.

While any browser task runs, a background loop captures a JPEG frame every
couple of seconds into data/live/. The dashboard polls the frame and shows a
small "what the agent sees right now" box. When no task is running the files
are cleared and the box hides itself.
"""

import asyncio
import json
import logging
import time

from . import config

log = logging.getLogger(__name__)

LIVE_DIR = config.DATA_DIR / "live"
LIVE_DIR.mkdir(exist_ok=True)
FRAME = LIVE_DIR / "frame.jpg"
STATUS = LIVE_DIR / "status.json"
INTERVAL_S = 2.0
FRESH_S = 15  # frames older than this mean "agent idle"


def clear() -> None:
    for f in (FRAME, STATUS):
        try:
            f.unlink(missing_ok=True)
        except OSError:
            pass


def current() -> dict:
    """Status for the dashboard: {'active': bool, 'label': str}."""
    try:
        st = json.loads(STATUS.read_text())
        if time.time() - st.get("updated_at", 0) < FRESH_S and FRAME.exists():
            return {"active": True, "label": st.get("label", "")}
    except Exception:
        pass
    return {"active": False, "label": ""}


async def stream(browser, label: str) -> None:
    """Capture frames until cancelled. Never raises; failures just skip a frame."""
    while True:
        try:
            data = await browser.take_screenshot(format="jpeg", quality=60)
            if data:
                tmp = FRAME.with_suffix(".jpg.tmp")
                tmp.write_bytes(data)
                tmp.replace(FRAME)  # atomic so the dashboard never reads a torn file
                STATUS.write_text(json.dumps({"label": label, "updated_at": time.time()}))
        except asyncio.CancelledError:
            raise
        except Exception:
            pass  # browser starting up or between pages; try again next tick
        await asyncio.sleep(INTERVAL_S)
