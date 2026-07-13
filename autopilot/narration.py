"""Write a demo-video narration script + walkthrough steps from the project.

Produces, via a single Anthropic text call:
- narration: the spoken voiceover text (one flowing script, no stage directions),
- walkthrough: ordered natural-language browser actions to perform on the running
  app while the narration plays, so the recording matches what's being said.
"""

import json
import logging
from pathlib import Path

import anthropic

from . import config
from .models import HackathonBrief

log = logging.getLogger(__name__)

_SYSTEM = """You are a product demo director. You write concise, energetic voiceover
scripts for hackathon demo videos and the matching on-screen actions. The narration
must sound natural when read aloud, avoid stage directions, and clearly explain what
the project does and why it wins on the hackathon's judging criteria."""

_PROMPT = """Hackathon: {title}
Theme: {theme}
Judging criteria: {criteria}

Project README:
---
{readme}
---

Write a demo video plan as JSON with exactly these keys:
- "narration": a single spoken script of about {words} words ({seconds} seconds when
  read at a natural pace). Open with a one-line hook, explain the problem, show what the
  project does, and close by tying it to the judging criteria. No headings, no bullet
  points, no "[pause]" markers -- just the words to be spoken.
- "walkthrough": an ordered list of 4-8 short natural-language UI actions to perform on
  the running app while narrating (e.g. "Open the home page", "Type 'hello' into the
  search box and press Enter", "Scroll down to the results", "Click the first card").
  Keep them concrete and achievable in a browser.
- "demo_commands": an ordered list of 2-5 real shell commands (runnable from the repo root)
  that DEMONSTRATE the project actually working -- prefer the project's own CLI/demo command
  and a command that shows meaningful output. Read the README's usage/run sections to get
  the exact commands. Do NOT include commands that start a long-running server or block
  (no "runserver", "npm run dev", "uvicorn", "streamlit run"). These are used to record a
  live terminal demo for command-line projects.
- "title_card": a punchy 2-6 word title to show at the start.

Return ONLY the JSON object."""


def _readme_text(workspace: Path) -> str:
    readme = workspace / "README.md"
    text = readme.read_text() if readme.exists() else ""
    brief = workspace / "BRIEF.md"
    if brief.exists():
        text = text + "\n\n" + brief.read_text()
    return text[:8000]


def write_plan(brief: HackathonBrief, workspace: Path) -> dict:
    words = int(config.DEMO_TARGET_SECONDS * 2.6)  # ~155 wpm
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    prompt = _PROMPT.format(
        title=brief.title,
        theme=brief.theme_summary,
        criteria="; ".join(brief.judging_criteria) or "innovation, execution, impact",
        readme=_readme_text(workspace),
        words=words,
        seconds=config.DEMO_TARGET_SECONDS,
    )
    plan = None
    last_error = "invalid plan"
    for attempt in range(2):
        request = prompt
        if attempt:
            request += (
                "\n\nYour previous response was unusable: "
                f"{last_error}. Return complete valid JSON and include 4-8 specific, "
                "interactive UI actions taken from the README's Demo walkthrough."
            )
        msg = client.messages.create(
            model=config.NARRATION_MODEL,
            # The plan includes narration plus up to eight detailed actions. Some
            # valid responses exceed 2k tokens and were being cut off mid-JSON.
            max_tokens=4000,
            system=_SYSTEM,
            messages=[{"role": "user", "content": request}],
        )
        raw = "".join(block.text for block in msg.content if block.type == "text").strip()
        try:
            candidate = _parse_json(raw)
        except (json.JSONDecodeError, TypeError, ValueError) as e:
            last_error = f"malformed JSON ({e})"
            continue
        walkthrough = candidate.get("walkthrough")
        if not candidate.get("narration"):
            last_error = "missing narration"
            continue
        if not isinstance(walkthrough, list) or not 4 <= len(walkthrough) <= 8:
            last_error = "walkthrough must contain 4-8 actions"
            continue
        plan = candidate
        break
    if plan is None:
        raise ValueError(f"narration model returned no usable plan: {last_error}")

    plan.setdefault("title_card", brief.title[:40])
    plan.setdefault("demo_commands", [])
    log.info("narration plan: %d words, %d steps",
             len(plan["narration"].split()), len(plan["walkthrough"]))
    return plan


def _parse_json(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("```", 2)[1]
        if raw.startswith("json"):
            raw = raw[4:]
    start = raw.find("{")
    if start == -1:
        return json.loads(raw)
    # Parse the FIRST complete JSON object and ignore anything after it (models
    # sometimes append commentary or a second object, which breaks json.loads).
    obj, _ = json.JSONDecoder().raw_decode(raw[start:])
    return obj
