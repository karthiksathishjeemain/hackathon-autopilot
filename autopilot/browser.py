"""Shared browser-agent plumbing.

Every browser task runs through run_browser_task(): a vision-driven agent
(screenshots + clicks, no scraping) on a persistent Chrome profile that
keeps the user's Devpost/GitHub sessions alive between cycles.
"""

import asyncio
import logging

from browser_use import Agent, Browser, ChatAnthropic

from . import config, live

log = logging.getLogger(__name__)

BLOCKED_HINTS = ("captcha", "verify you are human", "log in", "sign in required", "blocked")


class HumanNeeded(Exception):
    """Raised when the browser agent hits something only the user can solve."""


def make_browser(headless: bool = True) -> Browser:
    return Browser(
        user_data_dir=str(config.BROWSER_PROFILE_DIR),
        headless=headless,
        keep_alive=False,
    )


def make_llm() -> ChatAnthropic:
    return ChatAnthropic(model=config.BROWSER_AGENT_MODEL, api_key=config.ANTHROPIC_API_KEY)


async def run_browser_task(
    task: str,
    output_model_schema=None,
    max_steps: int | None = None,
    headless: bool = True,
    screenshot_out=None,
    live_label: str | None = None,
):
    """Run one browser-agent task and return its final result.

    Returns the structured object when output_model_schema is given,
    otherwise the agent's final text. Raises HumanNeeded when the agent
    reports a login wall / CAPTCHA it cannot get past.
    """
    if headless:
        blocker_instructions = (
            "\n\nIMPORTANT: If you hit a CAPTCHA, an unexpected login wall, or a page that "
            "requires human verification, stop immediately and report exactly "
            "'HUMAN_NEEDED: <what is blocking you>' as your final answer."
        )
    else:
        # Headed mode: a human can see the window and solve blockers live.
        blocker_instructions = (
            "\n\nIMPORTANT: This browser window is visible to a human supervisor. If you hit "
            "a CAPTCHA or human-verification challenge, DO NOT try to solve it yourself. "
            "Wait and re-check the page every 15 seconds for up to 5 minutes to give the "
            "human time to solve it in the window; once it clears, continue the task. If it "
            "is still blocking after that, report exactly "
            "'HUMAN_NEEDED: <what is blocking you>' as your final answer."
        )

    browser = make_browser(headless=headless)
    agent = Agent(
        task=task + blocker_instructions,
        llm=make_llm(),
        browser=browser,
        use_vision=True,
        output_model_schema=output_model_schema,
    )
    label = live_label or task.strip().splitlines()[0][:80]
    streamer = asyncio.create_task(live.stream(browser, label))
    try:
        history = await agent.run(max_steps=max_steps or config.MAX_AGENT_STEPS)
    finally:
        streamer.cancel()
        try:
            await streamer
        except (asyncio.CancelledError, Exception):
            pass
        live.clear()
        try:
            await browser.kill()
        except Exception:
            pass

    if screenshot_out is not None:
        _save_last_screenshot(history, screenshot_out)

    final = history.final_result()
    if final is None:
        raise RuntimeError("browser agent finished without a result")

    text = final if isinstance(final, str) else str(final)
    if "HUMAN_NEEDED" in text:
        raise HumanNeeded(text.split("HUMAN_NEEDED:", 1)[-1].strip())

    if output_model_schema is not None and isinstance(final, str):
        return output_model_schema.model_validate_json(final)
    return final


def _save_last_screenshot(history, out_path) -> None:
    """Best-effort copy of the agent's last screenshot as submission proof."""
    try:
        paths = history.screenshot_paths() if hasattr(history, "screenshot_paths") else []
        paths = [p for p in paths if p]
        if paths:
            import shutil

            shutil.copy(paths[-1], out_path)
            log.info("proof screenshot saved to %s", out_path)
    except Exception:
        log.exception("could not save proof screenshot")
