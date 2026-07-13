"""Submitter: fills in the Devpost submission form through the browser agent."""

import json
import logging
import time
from pathlib import Path

from . import config
from .browser import run_browser_task
from .models import HackathonBrief
from .notify import notify

log = logging.getLogger(__name__)


def _fit_description(text: str, limit: int = 6000) -> str:
    """Fit Devpost's story limit without cutting a sentence/code line mid-word."""
    if len(text) <= limit:
        return text
    suffix = "\n\n---\nFull documentation is available in the linked GitHub repository."
    body = text[: limit - len(suffix)]
    for separator in ("\n\n", "\n", " "):
        if separator in body:
            body = body.rsplit(separator, 1)[0]
            break
    return body.rstrip() + suffix


SUBMIT_TASK_TEMPLATE = """
Go to {hackathon_url} and start a project submission (look for a button like
"Submit a project" / "Enter a submission" / "Manage submission"). You are already
logged into Devpost in this browser.

Fill in the submission form using this information:
- Project name: {project_name}
- Tagline: {tagline}
- The full project story/description below (adapt it to whatever text fields the form has;
  use markdown if the field supports it):
---
{description}
---
- GitHub repository URL: {repo_url}
- Try-it-out / demo link: {demo_url}
- Built with (technologies): {built_with}
- Demo/pitch video URL (put this in the video field, e.g. "Video demo link"): {video_url}
- For dropdowns or checkboxes (like prize categories or tracks), pick the ones that best
  match the project description. For required fields not covered above, answer sensibly
  and truthfully based on the description.
{video_instruction}

{final_step}

After that, take note of what the page shows and report a short confirmation of what you did,
including the submission's URL if visible.
"""

FINAL_STEP_SUBMIT = (
    "Then submit the project for real: click the final Submit button and confirm, "
    "so the project appears as submitted on the hackathon."
)
FINAL_STEP_DRY_RUN = (
    "IMPORTANT - THIS IS A DRY RUN: fill everything in and save it as a DRAFT if the form "
    "allows, but DO NOT click the final Submit/Publish button. Stop right before submitting."
)


async def submit(brief: HackathonBrief, repo_url: str, project_meta: dict) -> tuple[str, str]:
    """Fill (and unless DRY_RUN, submit) the Devpost form.

    Returns (confirmation_text, proof_screenshot_path).
    """
    video_url = project_meta.get("video_url") or ""
    video_instruction = (
        "- Make sure the demo video link above is entered in the submission's video field."
        if video_url
        else "- This submission must have NO demo video: if the form's video field already "
             "contains a link (e.g. from an earlier draft), DELETE its contents and save, "
             "otherwise leave video fields empty."
    )
    task = SUBMIT_TASK_TEMPLATE.format(
        hackathon_url=brief.url,
        project_name=project_meta["name"],
        tagline=project_meta["tagline"],
        description=project_meta["description"],
        repo_url=repo_url,
        demo_url=project_meta.get("demo_url") or repo_url,
        built_with=project_meta.get("built_with", ""),
        video_url=video_url or "(none)",
        video_instruction=video_instruction,
        final_step=FINAL_STEP_DRY_RUN if config.DRY_RUN else FINAL_STEP_SUBMIT,
    )
    # Always headed: Devpost shows CAPTCHAs on submission, and a visible window
    # lets the user solve one in seconds while the agent waits and then continues.
    notify(
        "Submitting: " + brief.title[:60],
        "Browser window is open. If a CAPTCHA appears, solve it there; I'll wait and continue.",
    )
    proof = config.LOGS_DIR / f"proof-{int(time.time())}.png"
    confirmation = await run_browser_task(
        task, headless=False, screenshot_out=proof,
        live_label=f"Filling Devpost submission: {brief.title[:60]}",
    )
    log.info("submitter finished: %s", str(confirmation)[:300])
    return str(confirmation), str(proof)


def _submission_metadata(workspace: Path) -> dict:
    """Optional per-project submission overrides (e.g. demo video URL)."""
    meta_file = workspace / "submission_metadata.json"
    if not meta_file.exists():
        return {}
    try:
        return json.loads(meta_file.read_text())
    except json.JSONDecodeError:
        log.warning("invalid submission_metadata.json in %s", workspace)
        return {}


def project_meta_from_workspace(workspace: Path, brief: HackathonBrief) -> dict:
    """Derive submission copy from the built project's README."""
    readme = workspace / "README.md"
    text = readme.read_text() if readme.exists() else ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    name = lines[0].lstrip("# ").strip() if lines else workspace.name
    tagline = next((line for line in lines[1:] if not line.startswith("#")), brief.theme_summary[:120])
    submission = _submission_metadata(workspace)
    meta = {
        "name": name[:60],
        "tagline": tagline[:120],
        "description": _fit_description(text or brief.theme_summary),
        "built_with": "",
        "demo_url": "",
    }
    if "demo_video_url" in submission:
        meta["video_url"] = submission.get("demo_video_url") or ""
    return meta
