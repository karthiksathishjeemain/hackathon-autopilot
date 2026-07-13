"""Scout: discover active hackathons on Devpost and read their rules into a brief."""

import logging

from . import config, db
from .browser import run_browser_task
from .models import HackathonBrief, ScoutListings

log = logging.getLogger(__name__)

DISCOVER_TASK = f"""
Go to {config.DEVPOST_OPEN_HACKATHONS_URL} .
This is Devpost's list of open, online, public hackathons sorted by deadline.
Look through the first two pages of results and collect up to 10 hackathons that:
- are still open for submissions,
- are online (not in-person),
- show a submission deadline that is not within the next 2 days.
For each, record the hackathon's own URL (like https://name.devpost.com), its title,
and the deadline converted to ISO 8601 UTC if you can determine it (else empty string).
"""

BRIEF_TASK_TEMPLATE = """
Go to {url} . You are researching this Devpost hackathon in depth.
Read the main overview page, then open and read the "Rules" page (usually /rules)
and any "Resources"/requirements sections. If there is an eligibility section, read it.

Extract, faithfully and without guessing:
- what the hackathon wants participants to build (theme_summary),
- the concrete submission requirements list,
- judging criteria and a one-line prize summary,
- whether a demo/pitch VIDEO is required for submission (requires_video),
- whether solo/individual entries are disallowed (requires_team),
- whether live judging / live pitching / in-person attendance is required,
- whether the rules prohibit AI-generated or AI-assisted work (prohibits_ai_assistance);
  if AI tools are explicitly allowed or not mentioned, this is false,
- eligibility restrictions (regions, age, student-only, etc.),
- the exact submission deadline in ISO 8601 UTC,
- which fields the submission form asks for, if listed anywhere.
"""


async def discover() -> int:
    """Find open hackathons and store new ones as 'discovered'. Returns count of new ones."""
    listings: ScoutListings = await run_browser_task(
        DISCOVER_TASK, output_model_schema=ScoutListings,
        live_label="Browsing Devpost for open hackathons",
    )
    new = 0
    for h in listings.hackathons:
        url = h.url.rstrip("/")
        if not url.startswith("http"):
            continue
        if db.upsert_discovered(url, h.title, h.deadline_utc or None):
            new += 1
            log.info("discovered: %s (%s)", h.title, url)
    return new


async def read_brief(url: str) -> HackathonBrief:
    """Deep-read one hackathon's pages into a structured brief."""
    brief: HackathonBrief = await run_browser_task(
        BRIEF_TASK_TEMPLATE.format(url=url), output_model_schema=HackathonBrief,
        live_label=f"Reading hackathon rules: {url}",
    )
    brief.url = url
    return brief
