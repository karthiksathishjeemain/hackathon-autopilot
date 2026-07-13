"""Once-a-day digest: emails you what is queued and needs your CAPTCHA.

Run on a daily schedule. Sends nothing when the queue is empty, so a quiet day
stays quiet. When submissions are waiting, you get one email (and a banner) that
reaches your phone, reminding you to run the submit queue.
"""

import logging
from datetime import datetime, timezone

from . import db
from .notify import send_digest

log = logging.getLogger(__name__)


def _hours_left(deadline_iso: str | None) -> float | None:
    if not deadline_iso:
        return None
    try:
        d = datetime.fromisoformat(deadline_iso.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return (d - datetime.now(timezone.utc)).total_seconds() / 3600.0
    except ValueError:
        return None


def build_digest() -> tuple[str, str] | None:
    ready = db.in_state("ready")
    paused = db.in_state("paused")
    if not ready and not paused:
        return None

    lines = ["Your Hackathon Autopilot has work waiting for you.\n"]
    if ready:
        lines.append(f"READY TO SUBMIT ({len(ready)}) -- solve one CAPTCHA each:")
        for r in ready:
            hl = _hours_left(r.get("deadline_utc"))
            when = f"{hl/24:.0f}d left" if hl and hl >= 48 else (f"{hl:.0f}h left" if hl else "deadline unknown")
            repo = r.get("repo_url") or "(no repo)"
            lines.append(f"  - {r['title']}  [{when}]  {repo}")
        lines.append("")
    if paused:
        lines.append(f"NEEDS ATTENTION ({len(paused)}):")
        for r in paused:
            lines.append(f"  - {r['title']}: {(r.get('failure_reason') or '')[:120]}")
        lines.append("")

    lines.append("To clear the queue, run this on your Mac:")
    lines.append("    cd ~/Projects/hackathon-autopilot && .venv/bin/python submit_queue.py")
    lines.append("\nA visible browser opens; solve each Devpost CAPTCHA when it appears and")
    lines.append("the agent finishes the rest. Dashboard: http://localhost:8765")

    subject = f"Hackathon Autopilot: {len(ready)} ready to submit"
    if not ready and paused:
        subject = f"Hackathon Autopilot: {len(paused)} need attention"
    return subject, "\n".join(lines)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    digest = build_digest()
    if digest is None:
        log.info("nothing queued; no digest sent")
        return
    subject, body = digest
    send_digest(subject, body)


if __name__ == "__main__":
    main()
