"""How the platform talks to the human: macOS notifications + email.

- notify(): local macOS banner (best for when you're at the Mac).
- needs_human(): urgent blocker banner.
- send_digest(): the once-a-day email (also banners) summarizing what is
  queued and waiting for you to clear CAPTCHAs.
"""

import logging
import subprocess

from . import email_notify

log = logging.getLogger(__name__)


def notify(title: str, message: str) -> None:
    log.info("NOTIFY: %s -- %s", title, message)
    script = f'display notification {_q(message)} with title {_q(title)} sound name "Basso"'
    try:
        subprocess.run(["osascript", "-e", script], check=False, timeout=10)
    except Exception:
        log.exception("failed to send macOS notification")


def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def needs_human(context: str, what_to_do: str) -> None:
    """Blocker that only the human can clear: banner on the Mac + email to the phone."""
    notify(f"Hackathon Autopilot needs you: {context}", what_to_do[:200])
    email_notify.send_email(
        f"Hackathon Autopilot needs you: {context[:80]}",
        f"{what_to_do}\n\n"
        "Once you've helped, the loop resumes automatically on the next cycle, or run:\n"
        "    cd ~/Projects/hackathon-autopilot && .venv/bin/python resume.py\n\n"
        "Dashboard: http://localhost:8765",
    )


def send_digest(subject: str, body: str) -> None:
    """Send the daily digest via both a macOS banner and email (for your phone)."""
    notify(subject, body.splitlines()[0] if body else subject)
    email_notify.send_email(subject, body)
