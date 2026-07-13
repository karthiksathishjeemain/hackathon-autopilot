"""Central configuration, loaded from .env with safe defaults."""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
BROWSER_AGENT_MODEL = os.getenv("BROWSER_AGENT_MODEL", "claude-sonnet-5")

DATA_DIR = PROJECT_ROOT / "data"
LOGS_DIR = PROJECT_ROOT / "logs"
BROWSER_PROFILE_DIR = PROJECT_ROOT / "browser_profile"
WORKSPACES_DIR = PROJECT_ROOT / "workspaces"
DB_PATH = DATA_DIR / "autopilot.db"

# The owner's idea backlog: at build time the agent picks the idea that best
# fits the hackathon's theme. You just keep this file updated.
IDEAS_FILE = Path(os.getenv("IDEAS_FILE", str(PROJECT_ROOT / "IDEAS.md")))

for _d in (DATA_DIR, LOGS_DIR, BROWSER_PROFILE_DIR, WORKSPACES_DIR):
    _d.mkdir(exist_ok=True)

# Hard caps -- these are what keep the loop from running away.
MAX_BUILDS_PER_CYCLE = int(os.getenv("MAX_BUILDS_PER_CYCLE", "1"))
MAX_AGENT_STEPS = int(os.getenv("MAX_AGENT_STEPS", "120"))
MIN_HOURS_LEFT = int(os.getenv("MIN_HOURS_LEFT", "48"))
MAX_BUILD_RETRIES = int(os.getenv("MAX_BUILD_RETRIES", "3"))

# When true, the Submitter stops before clicking the final Submit button.
DRY_RUN = os.getenv("DRY_RUN", "true").lower() != "false"

# --- Demo video generation ---
# When true, hackathons that require a demo video are no longer skipped; the
# demo agent records a walkthrough, narrates it, and uploads it (unlisted) to YouTube.
ENABLE_DEMO_VIDEO = os.getenv("ENABLE_DEMO_VIDEO", "true").lower() != "false"

# Text-to-speech provider for the voiceover: "elevenlabs" or "openai".
DEMO_TTS_PROVIDER = os.getenv("DEMO_TTS_PROVIDER", "elevenlabs").lower()
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
# Default voice "Adam" -- a premade voice usable on the ElevenLabs free tier
# (the "Rachel" library voice requires a paid plan via API).
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "pNInz6obpgDQGcFmaJgB")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_TTS_VOICE = os.getenv("OPENAI_TTS_VOICE", "alloy")
OPENAI_TTS_MODEL = os.getenv("OPENAI_TTS_MODEL", "tts-1")

# Model for the per-project dashboard chat (understands your request, dispatches work).
OPENAI_CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")

# Model for writing the narration script (plain Anthropic text call).
NARRATION_MODEL = os.getenv("NARRATION_MODEL", BROWSER_AGENT_MODEL)

# Target demo length in seconds (narration is written to roughly fit this).
DEMO_TARGET_SECONDS = int(os.getenv("DEMO_TARGET_SECONDS", "50"))

DEMO_DIR = DATA_DIR / "demos"
DEMO_DIR.mkdir(exist_ok=True)

# --- Participant profile (used by the LLM to judge eligibility) ---
PARTICIPANT_PROFILE = os.getenv(
    "PARTICIPANT_PROFILE",
    "An individual developer based in India, of legal age of majority, participating solo.",
)

# --- Email notifications (so alerts reach your phone) ---
# Preferred: AgentMail (email API for agents -- just an API key, no SMTP setup).
AGENTMAIL_API_KEY = os.getenv("AGENTMAIL_API_KEY", "")
AGENTMAIL_INBOX_ID = os.getenv("AGENTMAIL_INBOX_ID", "")  # auto-created if empty

# Fallback: classic SMTP (e.g. Gmail App Password) if you don't use AgentMail.
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
EMAIL_FROM = os.getenv("EMAIL_FROM", "") or SMTP_USER

# Where digests are delivered (your personal address, visible on your phone).
EMAIL_TO = os.getenv("EMAIL_TO", "") or SMTP_USER

DEVPOST_OPEN_HACKATHONS_URL = (
    "https://devpost.com/hackathons?challenge_type[]=online&open_to[]=public"
    "&status[]=open&order_by=deadline"
)
