"""Compose the final demo mp4: walkthrough video + narration audio.

The silent recording is looped/trimmed to the narration length, a short title
card is prepended, and the voiceover is muxed in. Output is a YouTube-ready mp4.
"""

import logging
import subprocess
from pathlib import Path

from . import config

log = logging.getLogger(__name__)


class ComposeError(Exception):
    pass


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ComposeError(f"ffmpeg failed: {proc.stderr[-800:]}")


def compose(video: Path, audio: Path, audio_seconds: float, title: str) -> Path:
    out = config.DEMO_DIR / f"demo-{video.parent.name}.mp4"
    total = max(audio_seconds + 1.0, 8.0)

    # The recorded clip is often shorter than the narration (the browser recorder
    # captures frames on visual change, not wall-clock). Loop the walkthrough to
    # fill the whole narration so the video keeps moving -- never a frozen tail.
    vf = (
        "scale=1280:720:force_original_aspect_ratio=decrease,"
        "pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30"
    )
    _run([
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", str(video),
        "-i", str(audio),
        "-filter_complex", f"[0:v]{vf}[v]",
        "-map", "[v]", "-map", "1:a",
        "-t", f"{total:.2f}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
        "-c:a", "aac", "-b:a", "192k",
        str(out),
    ])
    if not out.exists() or out.stat().st_size == 0:
        raise ComposeError("composition produced no output")
    log.info("composed demo video: %s (%.1fs, looped from %.1fs clip)",
             out.name, total, _probe_seconds(video))
    return out


def _probe_seconds(path: Path) -> float:
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True,
    )
    try:
        return float(p.stdout.strip())
    except ValueError:
        return 0.0
