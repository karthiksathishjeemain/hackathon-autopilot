"""Email notifications so alerts reach your phone.

Two providers, tried in this order:
1. AgentMail (preferred) -- an email API for agents. Needs only AGENTMAIL_API_KEY
   and EMAIL_TO in .env. An inbox is auto-created on first send and cached.
2. SMTP fallback (e.g. Gmail App Password) via SMTP_USER/SMTP_PASSWORD.

If neither is configured, send_email() is a no-op so the platform keeps working.
"""

import json
import logging
import smtplib
import ssl
import urllib.error
import urllib.request
from email.message import EmailMessage

from . import config

log = logging.getLogger(__name__)

AGENTMAIL_API = "https://api.agentmail.to/v0"
_INBOX_CACHE = config.DATA_DIR / "agentmail_inbox.txt"


def is_configured() -> bool:
    if config.AGENTMAIL_API_KEY and config.EMAIL_TO:
        return True
    return bool(config.SMTP_USER and config.SMTP_PASSWORD and config.EMAIL_TO)


def send_email(subject: str, body: str) -> bool:
    """Send a plain-text email. Returns True on success, False otherwise."""
    if config.AGENTMAIL_API_KEY and config.EMAIL_TO:
        if _send_agentmail(subject, body):
            return True
        log.warning("AgentMail send failed; trying SMTP fallback")
    if config.SMTP_USER and config.SMTP_PASSWORD and config.EMAIL_TO:
        return _send_smtp(subject, body)
    log.info("email not configured; skipping email: %s", subject)
    return False


# --- AgentMail -------------------------------------------------------------

def _agentmail_request(method: str, path: str, payload: dict | None = None) -> dict:
    req = urllib.request.Request(
        AGENTMAIL_API + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        method=method,
        headers={
            "Authorization": f"Bearer {config.AGENTMAIL_API_KEY}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode() or "{}")


def _agentmail_inbox() -> str | None:
    """Return the inbox to send from, creating and caching one if needed."""
    if config.AGENTMAIL_INBOX_ID:
        return config.AGENTMAIL_INBOX_ID
    if _INBOX_CACHE.exists():
        cached = _INBOX_CACHE.read_text().strip()
        if cached:
            return cached
    try:
        # Reuse an existing inbox on the account before creating a new one.
        listing = _agentmail_request("GET", "/inboxes")
        inboxes = listing.get("inboxes") or []
        if inboxes:
            inbox_id = inboxes[0].get("inbox_id")
        else:
            created = _agentmail_request(
                "POST", "/inboxes",
                {"username": "hackathon-autopilot", "display_name": "Hackathon Autopilot"},
            )
            inbox_id = created.get("inbox_id")
        if inbox_id:
            _INBOX_CACHE.write_text(inbox_id)
        return inbox_id
    except Exception:
        log.exception("failed to get/create AgentMail inbox")
        return None


def _send_agentmail(subject: str, body: str) -> bool:
    inbox = _agentmail_inbox()
    if not inbox:
        return False
    try:
        _agentmail_request(
            "POST", f"/inboxes/{inbox}/messages/send",
            {"to": config.EMAIL_TO, "subject": subject, "text": body},
        )
        log.info("email sent via AgentMail: %s", subject)
        return True
    except urllib.error.HTTPError as e:
        log.error("AgentMail send failed (%s): %s", e.code, e.read().decode()[:300])
        return False
    except Exception:
        log.exception("AgentMail send failed: %s", subject)
        return False


# --- SMTP fallback ----------------------------------------------------------

def _send_smtp(subject: str, body: str) -> bool:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = config.EMAIL_FROM
    msg["To"] = config.EMAIL_TO
    msg.set_content(body)
    try:
        ctx = ssl.create_default_context()
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=30) as server:
            server.starttls(context=ctx)
            server.login(config.SMTP_USER, config.SMTP_PASSWORD)
            server.send_message(msg)
        log.info("email sent via SMTP: %s", subject)
        return True
    except Exception:
        log.exception("SMTP send failed: %s", subject)
        return False
