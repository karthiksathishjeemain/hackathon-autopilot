"""Rules filter: decides whether a hackathon qualifies for autonomous entry.

A hackathon is skipped when it cannot be completed end-to-end without the
user (video, team, live judging) or when entering would break its rules
(AI prohibition, eligibility). Eligibility is judged by the LLM against the
participant profile in .env -- not by keyword heuristics.
"""

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

import anthropic

from . import config
from .models import HackathonBrief

log = logging.getLogger(__name__)

_ELIGIBILITY_PROMPT = """You judge hackathon eligibility.

PARTICIPANT: {profile}

HACKATHON: {title}
ELIGIBILITY RULES (verbatim from the hackathon page):
{notes}

Would this participant be eligible to enter? Standard boilerplate like
"age of majority", "18+", "void where prohibited", "open to all except
sanctioned countries", or inclusive lists ("students, developers, enthusiasts")
does NOT exclude this participant. Only answer ineligible when a rule clearly
excludes them (e.g. students-only when they are not a student, residency
restricted to countries that exclude theirs, employees-only, invite-only).

Reply with ONLY this JSON: {{"eligible": true/false, "reason": "<one short sentence>"}}"""


@dataclass
class Verdict:
    qualified: bool
    reasons: list[str]
    score: float = 0.0


def evaluate(brief: HackathonBrief) -> Verdict:
    reasons: list[str] = []

    if brief.requires_video and not config.ENABLE_DEMO_VIDEO:
        reasons.append("requires a demo video")
    if brief.requires_team:
        reasons.append("solo entries not allowed")
    if brief.requires_live_or_inperson:
        reasons.append("requires live judging or in-person attendance")
    if brief.prohibits_ai_assistance:
        reasons.append("rules prohibit AI-assisted work")

    hours_left = _hours_until(brief.deadline_utc)
    if hours_left is None:
        reasons.append("could not determine deadline")
    elif hours_left < config.MIN_HOURS_LEFT:
        reasons.append(f"only {hours_left:.0f}h left (< {config.MIN_HOURS_LEFT}h minimum)")

    eligible, why = _llm_eligibility(brief)
    if not eligible:
        reasons.append(f"not eligible: {why}")

    if reasons:
        return Verdict(qualified=False, reasons=reasons)

    # Simple winnability score: prefer clear requirements and generous time.
    score = 1.0
    if brief.requirements:
        score += min(len(brief.requirements), 5) * 0.2
    if hours_left:
        score += min(hours_left / 168.0, 2.0)  # up to +2 for >= 2 weeks
    if brief.prizes_summary:
        score += 0.5
    return Verdict(qualified=True, reasons=["qualified"], score=score)


def _llm_eligibility(brief: HackathonBrief) -> tuple[bool, str]:
    """Ask the LLM whether the participant qualifies. Defaults to eligible on
    empty rules or API failure -- Devpost itself is the final gate anyway."""
    notes = (brief.eligibility_notes or "").strip()
    if not notes:
        return True, "no eligibility restrictions listed"
    try:
        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        resp = client.messages.create(
            model=config.NARRATION_MODEL,
            max_tokens=200,
            messages=[{
                "role": "user",
                "content": _ELIGIBILITY_PROMPT.format(
                    profile=config.PARTICIPANT_PROFILE,
                    title=brief.title,
                    notes=notes[:2000],
                ),
            }],
        )
        text = next(
            (b.text for b in resp.content if getattr(b, "type", "") == "text"), ""
        ).strip()
        start, end = text.find("{"), text.rfind("}")
        verdict = json.loads(text[start:end + 1])
        return bool(verdict.get("eligible", True)), str(verdict.get("reason", ""))[:200]
    except Exception:
        log.exception("LLM eligibility check failed; assuming eligible")
        return True, "eligibility check unavailable, assuming eligible"


def _hours_until(deadline_iso: str) -> float | None:
    if not deadline_iso:
        return None
    try:
        deadline = datetime.fromisoformat(deadline_iso.replace("Z", "+00:00"))
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        return (deadline - datetime.now(timezone.utc)).total_seconds() / 3600.0
    except ValueError:
        return None
