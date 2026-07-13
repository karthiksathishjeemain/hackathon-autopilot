"""Text-to-speech for the demo voiceover. Pluggable: ElevenLabs or OpenAI.

Produces an mp3 file and returns (path, duration_seconds).
"""

import logging
import subprocess
from pathlib import Path

import httpx

from . import config

log = logging.getLogger(__name__)


class TTSError(Exception):
    pass


def synthesize(text: str, out_path: Path) -> tuple[Path, float]:
    """Synthesize with the configured provider, falling back down the chain.

    Quota/auth problems shouldn't stall the whole pipeline: a demo with a
    stand-in voice beats no demo. Order: configured provider first, then the
    other API, then the macOS system voice (always available, free).
    """
    if config.DEMO_TTS_PROVIDER == "openai":
        chain = [("openai", _openai), ("elevenlabs", _elevenlabs)]
    else:
        chain = [("elevenlabs", _elevenlabs), ("openai", _openai)]
    chain.append(("macos-say", _macos_say))

    last_err: Exception | None = None
    for name, fn in chain:
        try:
            fn(text, out_path)
            break
        except TTSError as e:
            log.warning("%s TTS failed (%s); trying next voice", name, str(e)[:200])
            last_err = e
    else:
        raise last_err or TTSError("no TTS provider produced audio")
    if not out_path.exists() or out_path.stat().st_size == 0:
        raise TTSError("TTS produced no audio")
    return out_path, _duration(out_path)


def _elevenlabs(text: str, out_path: Path) -> None:
    if not config.ELEVENLABS_API_KEY:
        raise TTSError("ELEVENLABS_API_KEY missing -- add it to .env or set DEMO_TTS_PROVIDER=openai")
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{config.ELEVENLABS_VOICE_ID}"
    resp = httpx.post(
        url,
        headers={"xi-api-key": config.ELEVENLABS_API_KEY, "accept": "audio/mpeg"},
        json={
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        },
        timeout=180,
    )
    if resp.status_code != 200:
        raise TTSError(f"ElevenLabs {resp.status_code}: {resp.text[:200]}")
    out_path.write_bytes(resp.content)


def _openai(text: str, out_path: Path) -> None:
    if not config.OPENAI_API_KEY:
        raise TTSError("OPENAI_API_KEY missing -- add it to .env or set DEMO_TTS_PROVIDER=elevenlabs")
    resp = httpx.post(
        "https://api.openai.com/v1/audio/speech",
        headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
        json={
            "model": config.OPENAI_TTS_MODEL,
            "voice": config.OPENAI_TTS_VOICE,
            "input": text,
            "response_format": "mp3",
        },
        timeout=180,
    )
    if resp.status_code != 200:
        raise TTSError(f"OpenAI TTS {resp.status_code}: {resp.text[:200]}")
    out_path.write_bytes(resp.content)


def _macos_say(text: str, out_path: Path) -> None:
    """Free offline fallback: the macOS system voice, converted to mp3."""
    aiff = out_path.with_suffix(".aiff")
    proc = subprocess.run(
        ["say", "-o", str(aiff), text], capture_output=True, text=True, timeout=300
    )
    if proc.returncode != 0:
        raise TTSError(f"macOS say failed: {proc.stderr[:200]}")
    proc = subprocess.run(
        ["ffmpeg", "-y", "-i", str(aiff), "-b:a", "192k", str(out_path)],
        capture_output=True, text=True, timeout=300,
    )
    aiff.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise TTSError(f"ffmpeg aiff->mp3 failed: {proc.stderr[-200:]}")


def _duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True,
    )
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0
