# Hackathon Autopilot

A loop-engineered platform that autonomously:

1. **Scouts** Devpost for open, online hackathons using a vision-based browser agent
   (`browser-use` + Claude) that looks at rendered pages and clicks like a human.
2. **Filters** them against their own rules — skips anything needing a demo video, a team,
   live judging, or that prohibits AI-assisted work.
3. **Builds** a project for qualifying hackathons with the headless Cursor agent
   (`cursor-agent` CLI), verifies it with the project's own `verify.sh`, and iterates on failures.
   Keep `IDEAS.md` at the repo root filled with your project ideas: the build agent picks the
   idea that best fits each hackathon's theme, and only invents its own when nothing fits.
4. **Publishes** the project to GitHub via `gh`.
5. **Makes a demo video** (when the hackathon requires one): writes a narration script,
   voices it with TTS, records a walkthrough of the running project, composes an mp4 with
   ffmpeg, and uploads it to YouTube as Unlisted.
6. **Queues for submission**: fully-prepared projects wait in a `ready` queue at the one
   step that needs a human — the Devpost CAPTCHA. A daily digest (email + macOS banner)
   tells you when submissions are waiting; you clear them all in one short sitting.

You are involved exactly twice: once at setup, and ~30 seconds a day to solve queued
CAPTCHAs when the digest pings you.

## Setup (one time)

```bash
cd ~/Projects/hackathon-autopilot

# 1. Configure
cp .env.example .env        # then put your ANTHROPIC_API_KEY in .env

# 2. Log the agent's browser into Devpost + GitHub (window opens, log in, press Enter)
.venv/bin/python setup_login.py

# 3. Make sure gh is authenticated (it already is if `gh auth status` shows your account)
gh auth status
```

## Running

```bash
# One manual cycle (recommended first, DRY_RUN=true is the default)
.venv/bin/python run.py

# Install the every-12-hours schedule
cp launchd/com.karthiksathish.hackathon-autopilot.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.karthiksathish.hackathon-autopilot.plist

# Kick a scheduled run right now
launchctl kickstart gui/$(id -u)/com.karthiksathish.hackathon-autopilot

# Uninstall the schedule
launchctl bootout gui/$(id -u)/com.karthiksathish.hackathon-autopilot
```

## Dashboard

A local web page showing every project the agent has built or is building, whether the
automation is scheduled, and whether a cycle is running right now:

```bash
.venv/bin/python dashboard.py    # then open http://localhost:8765
```

It reads the same SQLite state (auto-refreshes every 10s), groups projects into
"In progress" vs "History", and shows GitHub links plus the submission proof screenshot.

## Demo videos

When `ENABLE_DEMO_VIDEO=true` (the default), hackathons that require a demo video are no
longer skipped. For each such hackathon the demo agent:

1. writes a ~75s narration script and matching on-screen walkthrough from the project,
2. synthesizes a voiceover (set `DEMO_TTS_PROVIDER` to `elevenlabs` or `openai` and add the
   matching key in `.env`),
3. records the running app (or a README walkthrough for non-web projects) with Playwright,
4. muxes audio + video into an mp4 with ffmpeg (saved under `data/demos/`),
5. uploads it to YouTube as **Unlisted** through your logged-in session and puts the link
   in the Devpost submission.

Requires `ffmpeg` (installed) and a one-time Google/YouTube login during `setup_login.py`.
Set `ENABLE_DEMO_VIDEO=false` to go back to skipping video hackathons.

### Narrate demos in your own voice

By default narration uses a stock ElevenLabs voice. To have every demo speak in **your**
voice instead, clone it once (needs an ElevenLabs paid plan -- Starter and up include
Instant Voice Cloning):

    .venv/bin/python setup_voice.py --record 90     # records 90s from the mic, clones, tests

or, if you already have a clean recording of yourself (1-2 min is plenty):

    .venv/bin/python setup_voice.py path/to/recording.m4a

The script uploads the sample, saves the new `ELEVENLABS_VOICE_ID` to `.env`, and plays a
test line back so you can hear the clone. All future demos use it automatically.
`--list` shows the voices already on your account.

## The submission queue (CAPTCHAs, batched)

The autonomous loop never stops for you mid-cycle. It takes every project all the way to
"ready": built, verified, on GitHub, demo video uploaded, metadata prepared. Submission on
Devpost is gated by a reCAPTCHA that only a human may solve, so ready projects queue up
instead.

- **Daily digest at 1:00 PM** — if anything is queued, you get an email (visible on your
  phone) plus a macOS banner listing what's waiting and each deadline. Quiet days send
  nothing.
- **Clearing the queue** — run this and solve each CAPTCHA as it appears (the agent does
  everything else, one project after another):

```bash
cd ~/Projects/hackathon-autopilot && .venv/bin/python submit_queue.py
```

- **Dashboard** — the queue is shown front-and-center: an amber banner with the count and
  the exact command, plus a "CAPTCHA queue" status card.

Email needs a one-time setup in `.env`: either an AgentMail API key
(`AGENTMAIL_API_KEY` + `EMAIL_TO`, easiest — get the key at agentmail.to) or classic
SMTP with a Gmail App Password. Without it you still get macOS banners.

## Is it automatic?

Yes. Once the launchd schedule above is installed, the full find -> build -> publish ->
demo loop runs on its own every 12 hours, and the digest checks the queue daily at 1:00 PM
(both survive reboots). You do not start the agent each time. The only manual moment is the
once-a-day CAPTCHA sitting described above.

## Going live

The default `DRY_RUN=true` fills submission forms but never clicks the final Submit button.
After you've watched a dry run and are happy, set `DRY_RUN=false` in `.env`.

## State and logs

- `data/autopilot.db` — SQLite pipeline state (`discovered -> qualified -> building -> built -> demoing -> ready -> submitted`, plus `skipped/paused/failed`). Nothing is ever entered twice.
- `logs/` — per-day cycle logs and submission proof screenshots.
- `workspaces/` — one folder per built project.
- `browser_profile/` — the agent's dedicated Chrome profile (your Devpost/GitHub sessions).

## Safety rails

- Max 1 build per cycle, bounded agent steps, bounded build retries (see `.env.example`).
- A lock file prevents overlapping cycles.
- Hackathons whose rules prohibit AI-assisted work are skipped automatically.
- CAPTCHAs are never bypassed — projects queue at the CAPTCHA gate and you clear them in
  one daily batch (email + dashboard tell you when).
- If a build genuinely needs something only you can provide (an API key, an account),
  the build agent writes `NEEDS_HUMAN.md` in the project workspace and you get an email
  + banner with the exact steps. Provide it, then wait for the next cycle or run
  `resume.py`; the agent re-checks the file and continues.
