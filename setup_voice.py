"""One-time setup: clone YOUR voice on ElevenLabs so every demo speaks as you.

Usage:
    .venv/bin/python setup_voice.py --record 90        # record 90s from the mic, then clone
    .venv/bin/python setup_voice.py sample1.m4a ...    # clone from existing audio file(s)
    .venv/bin/python setup_voice.py --list             # list voices already on the account

Needs ELEVENLABS_API_KEY in .env and a plan with Instant Voice Cloning (Starter+).
On success the new voice_id is written to .env as ELEVENLABS_VOICE_ID, which the
demo pipeline already uses for every narration.

Tips for the sample: 1-2 minutes total, quiet room, talk naturally (read anything
aloud). More clean audio = closer clone.
"""

import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import httpx  # noqa: E402

from autopilot import config  # noqa: E402

API = "https://api.elevenlabs.io/v1"
VOICE_NAME = "My Voice (hackathon demos)"
ENV_FILE = config.PROJECT_ROOT / ".env"


def _headers() -> dict:
    if not config.ELEVENLABS_API_KEY:
        raise SystemExit("ELEVENLABS_API_KEY missing in .env -- add it first.")
    return {"xi-api-key": config.ELEVENLABS_API_KEY}


def list_voices() -> None:
    resp = httpx.get(f"{API}/voices", headers=_headers(), timeout=30)
    if resp.status_code == 401:
        raise SystemExit(
            "ElevenLabs rejected the API key for voice management (401).\n"
            "Your key probably only has Text-to-Speech permission. Create a key with\n"
            "'Voices' read+write access at https://elevenlabs.io/app/settings/api-keys\n"
            "and update ELEVENLABS_API_KEY in .env."
        )
    resp.raise_for_status()
    for v in resp.json().get("voices", []):
        marker = "  <-- currently used" if v["voice_id"] == config.ELEVENLABS_VOICE_ID else ""
        print(f"{v['voice_id']}  {v['name']}  ({v.get('category', '?')}){marker}")


def record(seconds: int) -> Path:
    """Record from the default macOS microphone with ffmpeg."""
    out = config.DATA_DIR / f"voice-sample-{int(time.time())}.m4a"
    print(f"Recording {seconds}s from your microphone. Speak naturally -- read anything aloud.")
    print("Starting in 3 seconds...")
    time.sleep(3)
    print("RECORDING NOW (Ctrl-C to stop early)")
    cmd = ["ffmpeg", "-y", "-f", "avfoundation", "-i", ":0",
           "-t", str(seconds), "-c:a", "aac", str(out)]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        err = e.stderr.decode(errors="replace")[-400:]
        raise SystemExit(
            f"Recording failed. Grant Terminal access to the microphone in\n"
            f"System Settings > Privacy & Security > Microphone, then retry.\n\n{err}"
        )
    except KeyboardInterrupt:
        pass  # partial recording is fine if long enough
    if not out.exists() or out.stat().st_size < 50_000:
        raise SystemExit("Recording too short or empty; try again.")
    print(f"Saved: {out}")
    return out


def clone(samples: list[Path]) -> str:
    files = [("files", (p.name, p.read_bytes(), "audio/mpeg")) for p in samples]
    print(f"Uploading {len(samples)} sample(s) to ElevenLabs for cloning...")
    resp = httpx.post(
        f"{API}/voices/add",
        headers=_headers(),
        data={"name": VOICE_NAME,
              "description": "Owner's cloned voice for automated hackathon demo narration"},
        files=files,
        timeout=300,
    )
    if resp.status_code != 200:
        detail = resp.text[:400]
        if "can_not_use_instant_voice_cloning" in detail or resp.status_code in (401, 403):
            raise SystemExit(
                "ElevenLabs refused the clone. Two usual causes:\n"
                "  1. Instant Voice Cloning needs a paid plan (Starter or higher).\n"
                "  2. The API key lacks 'Voices' write permission -- create one with it at\n"
                "     https://elevenlabs.io/app/settings/api-keys and update .env.\n\n"
                f"API said: {detail}"
            )
        raise SystemExit(f"ElevenLabs error {resp.status_code}: {detail}")
    voice_id = resp.json()["voice_id"]
    print(f"Voice created: {voice_id}")
    return voice_id


def save_voice_id(voice_id: str) -> None:
    text = ENV_FILE.read_text() if ENV_FILE.exists() else ""
    line = f"ELEVENLABS_VOICE_ID={voice_id}"
    if re.search(r"^ELEVENLABS_VOICE_ID=.*$", text, flags=re.M):
        text = re.sub(r"^ELEVENLABS_VOICE_ID=.*$", line, text, flags=re.M)
    else:
        text = text.rstrip("\n") + f"\n{line}\n"
    ENV_FILE.write_text(text)
    print(f"Saved to .env: {line}")


def verify(voice_id: str) -> None:
    """Synthesize a short line with the new voice and play it back."""
    print("Testing the cloned voice...")
    resp = httpx.post(
        f"{API}/text-to-speech/{voice_id}",
        headers={**_headers(), "accept": "audio/mpeg"},
        json={"text": "This is my cloned voice. Every demo from now on will sound like me.",
              "model_id": "eleven_multilingual_v2",
              "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}},
        timeout=120,
    )
    resp.raise_for_status()
    test = config.DATA_DIR / "voice-clone-test.mp3"
    test.write_bytes(resp.content)
    print(f"Test audio: {test} (playing it now)")
    subprocess.run(["afplay", str(test)], check=False)


def main() -> None:
    args = sys.argv[1:]
    if args == ["--list"]:
        list_voices()
        return

    if args and args[0] == "--record":
        seconds = int(args[1]) if len(args) > 1 else 90
        samples = [record(seconds)]
    elif args:
        samples = [Path(a).expanduser() for a in args]
        missing = [p for p in samples if not p.is_file()]
        if missing:
            raise SystemExit(f"file(s) not found: {', '.join(map(str, missing))}")
    else:
        raise SystemExit(__doc__)

    voice_id = clone(samples)
    save_voice_id(voice_id)
    verify(voice_id)
    print("\nDone. All future demo narrations use your voice automatically.")


if __name__ == "__main__":
    main()
