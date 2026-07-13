"""Builder: turns a hackathon brief into a working, published project.

Heavy coding is delegated to the headless Cursor agent (cursor-agent CLI),
verified with the project's own verify.sh, then published via gh.
"""

import logging
import os
import re
import shutil
import signal
import subprocess
from pathlib import Path

from . import config
from .browser import HumanNeeded
from .models import HackathonBrief

log = logging.getLogger(__name__)

BUILD_TIMEOUT_S = 60 * 60  # one hour per build attempt
VERIFY_TIMEOUT_S = 10 * 60


class BuildError(Exception):
    pass


def cursor_agent_bin() -> str:
    for name in ("cursor-agent", "agent"):
        path = shutil.which(name) or shutil.which(name, path=str(Path.home() / ".local/bin"))
        if path:
            return path
    raise BuildError(
        "cursor-agent CLI not found. Install with: curl https://cursor.com/install -fsS | bash"
    )


BUILD_PROMPT = """You are building a hackathon submission project in this empty directory.
Read BRIEF.md for the hackathon's theme, requirements, and judging criteria.

Build a complete, working, impressive project that satisfies the requirements.

IMPORTANT - build a project with a real WEB UI (this is required unless the hackathon
theme makes a web app impossible, e.g. a hardware-only or CLI-only requirement). The
submission will be demoed by recording a browser clicking through the running app, so a
visual, interactive interface is what makes the demo compelling. Concretely:

- Build a web app the user opens in a browser: a clear landing view, and interactive
  controls (buttons, text inputs, forms, visible results that update on interaction).
- Make the core value visible on screen -- when the user interacts, something meaningful
  should visibly happen (results render, a chart updates, output appears), not just logs.
- Start with ONE command and serve on a local HTTP port using one of these conventions so
  it can be launched automatically:
    * Node: add an npm "dev" or "start" script that reads the PORT env var, OR
    * Python: put the entrypoint in `app.py` or `main.py` using Flask, FastAPI (uvicorn
      app:app), Streamlit, or Gradio, listening on 0.0.0.0 and honoring the PORT env var
      (default to a common port like 8000 if PORT is unset -- NEVER use port 8765, it is
      reserved by local tooling on this machine), OR
    * a static site with an `index.html` at the repo root.
- Keep any heavy work fast/mockable so the UI is responsive during a live demo; do not
  require paid services, API keys, or GPUs to run the demo.

Also:
- BRIEF.md may contain an "Owner's idea backlog" section. If one of those ideas fits this
  hackathon's theme, build THAT idea, adapted to the requirements and judging criteria.
  If several fit, pick the one you can make most impressive; if none fit, invent your own.
- Add a "## Demo walkthrough" section to README.md listing 4-8 concrete UI actions a viewer
  should take to see the app shine (e.g. "Type a repo URL and click Analyze", "Open the
  Results tab"). This drives the recorded demo.
- Write a strong README.md overall: what it does, why it matters, how to run it, and the
  architecture. Judges read the README first.
- Create an executable `verify.sh` at the repo root that installs deps and runs the tests /
  a smoke check (for a web app, at least import/start-up checks), exiting non-zero on
  failure. Keep it under 5 minutes.
- Do not include any secrets. Do not reference this automation setup anywhere.
- Never use port 8765 anywhere (it is reserved by local tooling on this machine), and do
  not leave the app's dev server or any background process running when you finish --
  start it only to check it works, then stop it. verify.sh must also clean up anything
  it starts.

IF YOU GET STUCK ON SOMETHING ONLY A HUMAN CAN PROVIDE: never invent fake API keys or
fake credentials, and prefer redesigning the project so it needs no paid services or
external accounts at all. But if after genuinely trying you cannot proceed without
something only the human supervisor can provide (an API key, an account, a system
permission, a paid service decision), create a file named exactly `NEEDS_HUMAN.md` at
the repo root containing:
  1. WHAT you need (be specific, e.g. "a free-tier OpenWeather API key"),
  2. WHY the project cannot work without it,
  3. EXACT steps for the human (where to sign up, what to copy),
  4. WHERE to put it (e.g. "paste it as WEATHER_API_KEY=... in .env in this directory").
Then stop working. If a NEEDS_HUMAN.md already exists from a previous session, first
check whether the human has now provided what it asks for (look for the .env values or
files it mentions); if yes, DELETE NEEDS_HUMAN.md and continue building; if no, leave
it in place and stop.

Work until `bash verify.sh` passes.
"""

FIX_PROMPT_TEMPLATE = """The project in this directory failed verification.
`bash verify.sh` exited with code {code}. Output (truncated):

{output}

Fix the project so that `bash verify.sh` passes. Do not weaken verify.sh to make it pass trivially.
"""


def _owner_ideas() -> str:
    """The owner's idea backlog (IDEAS.md at the project root), if any."""
    try:
        if config.IDEAS_FILE.exists():
            return config.IDEAS_FILE.read_text().strip()
    except OSError:
        pass
    return ""


def prepare_workspace(brief: HackathonBrief) -> Path:
    slug = re.sub(r"[^a-z0-9-]+", "-", brief.title.lower()).strip("-")[:50] or "project"
    workspace = config.WORKSPACES_DIR / slug
    workspace.mkdir(parents=True, exist_ok=True)
    brief_md = [
        f"# {brief.title}",
        f"\nHackathon: {brief.url}",
        f"\nDeadline (UTC): {brief.deadline_utc}",
        f"\n## Theme\n{brief.theme_summary}",
        "\n## Requirements",
        *[f"- {r}" for r in brief.requirements],
        "\n## Judging criteria",
        *[f"- {c}" for c in brief.judging_criteria],
    ]
    ideas = _owner_ideas()
    if ideas:
        brief_md += ["\n## Owner's idea backlog", ideas[:4000]]
    (workspace / "BRIEF.md").write_text("\n".join(brief_md))
    return workspace


def _run_cursor_agent(workspace: Path, prompt: str) -> None:
    cmd = [cursor_agent_bin(), "-p", prompt, "--output-format", "text", "--force"]
    log.info("cursor-agent building in %s", workspace)
    # Output goes to a file, NOT a pipe: the agent sometimes leaves background
    # children behind (e.g. a dev server it started to test the app), and any
    # child holding the inherited pipe would block us until the timeout even
    # after cursor-agent itself exits. A file has no such reader-side wait.
    out_path = config.LOGS_DIR / f"build-{workspace.name}.log"
    with open(out_path, "w") as out:
        proc = subprocess.Popen(
            cmd, cwd=workspace, stdout=out, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, start_new_session=True,
        )
        try:
            returncode = proc.wait(timeout=BUILD_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            raise BuildError(
                f"cursor-agent still running after {BUILD_TIMEOUT_S // 60} minutes; "
                f"killed (output: {out_path})"
            )
        finally:
            # Kill the agent's whole process group: on timeout this ends the
            # run; on success it reaps any dev server the agent forgot to stop.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    if returncode != 0:
        tail = out_path.read_text()[-2000:] if out_path.exists() else ""
        raise BuildError(f"cursor-agent exited {returncode}: {tail}")


def _verify(workspace: Path) -> tuple[bool, int, str]:
    script = workspace / "verify.sh"
    if not script.exists():
        return False, -1, "verify.sh missing"
    proc = subprocess.run(
        ["bash", "verify.sh"], cwd=workspace, capture_output=True, text=True,
        timeout=VERIFY_TIMEOUT_S,
    )
    output = (proc.stdout + "\n" + proc.stderr)[-4000:]
    return proc.returncode == 0, proc.returncode, output


def _check_needs_human(workspace: Path) -> None:
    """If the build agent escalated via NEEDS_HUMAN.md, surface it to the user."""
    marker = workspace / "NEEDS_HUMAN.md"
    if marker.exists():
        content = marker.read_text().strip()
        log.warning("build agent needs the human:\n%s", content[:500])
        raise HumanNeeded(
            "The build needs something only you can provide.\n\n"
            f"{content}\n\n"
            f"(File: {marker})\n"
            "After providing it, leave the file in place -- the next cycle re-checks it, "
            "or run `.venv/bin/python resume.py` to continue immediately."
        )


def build(brief: HackathonBrief) -> Path:
    """Build (and iteratively fix) the project. Returns the workspace path."""
    workspace = prepare_workspace(brief)
    _run_cursor_agent(workspace, BUILD_PROMPT)
    _check_needs_human(workspace)

    for attempt in range(config.MAX_BUILD_RETRIES + 1):
        ok, code, output = _verify(workspace)
        if ok:
            log.info("verification passed for %s", workspace.name)
            return workspace
        if attempt == config.MAX_BUILD_RETRIES:
            raise BuildError(f"verification still failing after retries: {output[-500:]}")
        log.warning("verify failed (exit %s), asking cursor-agent to fix (attempt %d)", code, attempt + 1)
        _run_cursor_agent(workspace, FIX_PROMPT_TEMPLATE.format(code=code, output=output))
        _check_needs_human(workspace)

    raise BuildError("unreachable")


def publish(workspace: Path) -> str:
    """Create a public GitHub repo from the workspace and push. Returns repo URL."""
    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=workspace, capture_output=True, text=True)

    if not (workspace / ".git").exists():
        git("init", "-b", "main")
    git("add", "-A")
    git("commit", "-m", "Hackathon submission")

    proc = subprocess.run(
        ["gh", "repo", "create", workspace.name, "--public", "--source", ".", "--push"],
        cwd=workspace, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        if "already exists" in proc.stderr.lower():
            push = git("push", "-u", "origin", "main")
            if push.returncode != 0:
                raise BuildError(f"git push failed: {push.stderr[-500:]}")
        else:
            raise BuildError(f"gh repo create failed: {proc.stderr[-500:]}")

    view = subprocess.run(
        ["gh", "repo", "view", "--json", "url", "-q", ".url"],
        cwd=workspace, capture_output=True, text=True,
    )
    url = view.stdout.strip()
    if not url:
        raise BuildError("could not determine repo URL after publish")
    log.info("published %s", url)
    return url
