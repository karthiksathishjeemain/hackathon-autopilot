"""Record a screen walkthrough of the built project as a (silent) video.

Primary path: detect how to run the project, start it, and drive a vision
browser agent through the walkthrough steps while Playwright records video.
Fallback: render the README to a local page and record a slow scroll, so a
video is always produced even for non-web projects.
"""

import asyncio
import html as _html
import json
import logging
import re
import socket
import subprocess
import time
from pathlib import Path

from browser_use import Agent, Browser

from . import config, live, termcast
from .browser import make_llm

log = logging.getLogger(__name__)

_BLOCKING_CMD = ("runserver", "npm run dev", "npm start", "uvicorn", "streamlit run",
                 "flask run", "http.server", "serve", "watch")

_URL_RE = re.compile(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0):(\d+)\S*")
_COMMON_PORTS = [3000, 5173, 5174, 8000, 8080, 8501, 7860, 4321, 3001, 5000, 8888]

# Ports that belong to the autopilot itself: never assign them to a project app
# and never treat something listening there as the app being demoed (otherwise
# the recorder can end up filming the dashboard).
RESERVED_PORTS = {8765}


class RecordError(Exception):
    pass


def _free_port() -> int:
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port not in RESERVED_PORTS:
            return port


def _port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _detect_run_command(workspace: Path) -> tuple[list[str] | None, dict, int | None]:
    """Return (command, env, fixed_port_or_None) for starting the app, or (None, {}, None)."""
    env: dict = {}
    pkg = workspace / "package.json"
    if pkg.exists():
        try:
            scripts = json.loads(pkg.read_text()).get("scripts", {})
        except Exception:
            scripts = {}
        for name in ("dev", "start", "preview", "serve"):
            if name in scripts:
                port = _free_port()
                env["PORT"] = str(port)  # respected by CRA/Next/many servers
                return (["npm", "run", name], env, None)

    for candidate in ("app.py", "main.py", "server.py", "streamlit_app.py"):
        f = workspace / candidate
        if f.exists():
            text = f.read_text(errors="ignore")[:4000]
            low = text.lower()
            port = _free_port()
            py = _venv_python(workspace)
            if "streamlit" in low:
                return ([py, "-m", "streamlit", "run", candidate,
                         "--server.port", str(port), "--server.headless", "true"], env, port)
            if "uvicorn" in low or "fastapi" in low:
                return ([py, "-m", "uvicorn", f"{candidate[:-3]}:app",
                         "--host", "0.0.0.0", "--port", str(port)], env, port)
            if "gradio" in low:
                env["GRADIO_SERVER_PORT"] = str(port)
                env["PORT"] = str(port)
                return ([py, candidate], env, port)
            if "flask" in low or "app.run" in low:
                env["FLASK_RUN_PORT"] = str(port)
                env["PORT"] = str(port)
                return ([py, candidate], env, port)
            # Generic: pass PORT so apps that read it bind where we expect.
            env["PORT"] = str(port)
            return ([py, candidate], env, port)

    if (workspace / "index.html").exists():
        port = _free_port()
        return (["python3", "-m", "http.server", str(port)], env, port)

    return (None, {}, None)


def _start_app(workspace: Path) -> tuple[subprocess.Popen | None, str | None]:
    cmd, extra_env, fixed_port = _detect_run_command(workspace)
    if not cmd:
        return None, None
    import os

    env = {**os.environ, **extra_env}
    log.info("starting app: %s", " ".join(cmd))
    try:
        proc = subprocess.Popen(
            cmd, cwd=workspace, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
    except FileNotFoundError as e:
        log.warning("cannot start app: %s", e)
        return None, None

    # Discover the URL: watch stdout for a printed URL, and probe likely ports.
    # Only accept a port that was CLOSED before we launched the app -- anything
    # already listening belongs to some other process (e.g. a leftover dev
    # server), and filming that would demo the wrong project.
    deadline = time.time() + 45
    candidate_ports = ([fixed_port] if fixed_port else []) + (
        [int(extra_env["PORT"])] if "PORT" in extra_env else []) + _COMMON_PORTS
    candidate_ports = [p for p in candidate_ports if p not in RESERVED_PORTS]
    already_open = {p for p in candidate_ports if _port_open(p)}
    candidate_ports = [p for p in candidate_ports if p not in already_open]
    import threading

    found: dict = {}

    def _reader():
        assert proc.stdout
        for line in proc.stdout:
            m = _URL_RE.search(line)
            if m and "port" not in found:
                port = int(m.group(1))
                if port not in RESERVED_PORTS and port not in already_open:
                    found["port"] = port
            if proc.poll() is not None:
                break

    threading.Thread(target=_reader, daemon=True).start()

    while time.time() < deadline:
        if proc.poll() is not None:
            log.warning("app process exited early")
            return None, None
        if "port" in found and _port_open(found["port"]):
            return proc, f"http://localhost:{found['port']}"
        for p in candidate_ports:
            if p and _port_open(p):
                return proc, f"http://localhost:{p}"
        time.sleep(1)

    _stop(proc)
    return None, None


def _stop(proc: subprocess.Popen | None) -> None:
    if not proc:
        return
    try:
        proc.terminate()
        proc.wait(timeout=10)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _venv_python(workspace: Path) -> str:
    cand = workspace / ".venv" / "bin" / "python"
    return str(cand) if cand.exists() else "python3"


_COMMON_BINS = {"python", "python3", "pytest", "make", "node", "npm", "npx", "go", "cargo",
                "java", "ruby", "php", "deno", "bun"}


def _allowed_bins(workspace: Path) -> set[str]:
    """Executables we trust to start a demo command: console scripts + venv bins + common tools."""
    bins = set(_COMMON_BINS)
    pyproject = workspace / "pyproject.toml"
    if pyproject.exists():
        in_scripts = False
        for line in pyproject.read_text(errors="ignore").splitlines():
            s = line.strip()
            if s.startswith("[project.scripts]") or s.startswith("[tool.poetry.scripts]"):
                in_scripts = True
                continue
            if in_scripts:
                if s.startswith("["):
                    in_scripts = False
                elif "=" in s:
                    bins.add(s.split("=")[0].strip().strip('"'))
    venv_bin = workspace / ".venv" / "bin"
    if venv_bin.exists():
        for f in venv_bin.iterdir():
            if f.is_file():
                bins.add(f.name)
    return bins


def _readme_commands(workspace: Path) -> list[str]:
    """Pull real shell commands out of README code blocks (anchored on known executables)."""
    readme = workspace / "README.md"
    if not readme.exists():
        return []
    allowed = _allowed_bins(workspace)
    text = readme.read_text(errors="ignore")
    cmds: list[str] = []
    for block in re.findall(r"```(?:bash|sh|shell|console)?\n(.*?)```", text, re.S):
        for raw in block.splitlines():
            line = raw.split("#", 1)[0].strip().lstrip("$").strip()
            if not line or not line.isascii():
                continue
            first = line.split()[0]
            if first not in allowed:
                continue
            if any(b in line for b in _BLOCKING_CMD):
                continue
            if line in cmds:
                continue
            cmds.append(line)
    return cmds[:4]


_PLACEHOLDER = ("path/to", "your-", "<", "example.", "/dir", " dir", "MODEL", "ORIG", "OPT")


def _references_missing_file(workspace: Path, cmd: str) -> bool:
    """Heuristic: drop demo commands pointing at placeholder or non-existent paths."""
    for tok in cmd.split()[1:]:
        if tok.startswith("-"):
            continue
        if any(ph in tok for ph in _PLACEHOLDER):
            return True
        if ("/" in tok or tok.endswith((".onnx", ".pt", ".json", ".csv", ".txt"))) \
                and not (workspace / tok).exists():
            return True
    return False


def _sanitize_commands(workspace: Path, commands: list[str]) -> list[str]:
    """Keep only real, self-contained demo commands (drop setup/no-op/noisy ones)."""
    allowed = _allowed_bins(workspace)
    drop_prefix = ("cd ", "source ", "pip ", "pip3 ", "git ", "export ", "ls", "cat ",
                   "echo ", "bash verify", "./verify", "chmod ", "python -m venv",
                   "python3 -m venv", "npm install", "npm ci")
    out: list[str] = []
    for cmd in commands:
        c = cmd.strip().lstrip("$").strip()
        if not c or not c.isascii():
            continue
        if c.startswith(drop_prefix) or any(b in c for b in _BLOCKING_CMD):
            continue
        if c.split()[0] not in allowed:
            continue
        if _references_missing_file(workspace, c) or c in out:
            continue
        out.append(c)
    return out


def _capture_cli(workspace: Path, commands: list[str]) -> list[dict]:
    """Run each demo command in the workspace and capture real output."""
    commands = _sanitize_commands(workspace, commands)
    if not commands:
        commands = _sanitize_commands(workspace, _readme_commands(workspace))
    if not commands:
        # Last resort: show the project's own verification running for real.
        commands = ["bash verify.sh"]

    py_bin = Path(_venv_python(workspace)).parent
    segments: list[dict] = []
    for cmd in commands:
        if any(b in cmd for b in _BLOCKING_CMD):
            continue
        if _references_missing_file(workspace, cmd):
            log.info("skipping demo command with placeholder/missing path: %s", cmd)
            continue
        shell = f'export PATH="{py_bin}:$PATH"; source .venv/bin/activate 2>/dev/null; {cmd}'
        try:
            proc = subprocess.run(
                ["bash", "-lc", shell], cwd=workspace,
                capture_output=True, text=True, timeout=90,
            )
            out = (proc.stdout + proc.stderr).strip()
        except subprocess.TimeoutExpired:
            out = "[demo command timed out after 90s]"
        except Exception as e:  # noqa: BLE001
            out = f"[could not run: {e}]"
        lines = out.splitlines()
        if len(lines) > 22:
            lines = lines[:21] + ["... (truncated)"]
        segments.append({"cmd": cmd, "output": "\n".join(lines)})
        if len(segments) >= 4:
            break
    return segments


def _terminal_page(workspace: Path, plan: dict, segments: list[dict], seconds: float) -> tuple[subprocess.Popen, str]:
    """Serve a self-playing animated terminal that types the real commands + output."""
    title = plan.get("title_card", workspace.name)
    first_sentence = re.split(r"(?<=[.!?])\s", plan.get("narration", ""))[0]
    subtitle = first_sentence[:110]
    data = json.dumps(segments)
    page = f"""<!DOCTYPE html><html><head><meta charset='utf-8'><title>{_html.escape(title)}</title>
<style>
  html,body{{margin:0;height:100%;background:#0a0e16;color:#d7e2f2;
    font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;overflow:hidden}}
  .stage{{height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;
    gap:22px;padding:28px;box-sizing:border-box}}
  .title{{text-align:center;max-width:1080px}} .title h1{{font-size:38px;margin:0 0 6px;
    background:linear-gradient(90deg,#7db4ff,#a884ff);-webkit-background-clip:text;
    -webkit-text-fill-color:transparent}} .title p{{margin:0 auto;color:#8ba0bd;font-size:15px;
    max-width:820px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
  .term{{width:min(1080px,92vw);height:62vh;background:#0f1420;border:1px solid #223049;
    border-radius:12px;box-shadow:0 24px 60px rgba(0,0,0,.5);display:flex;flex-direction:column;overflow:hidden}}
  .bar{{height:38px;min-height:38px;background:#161d2b;display:flex;align-items:center;gap:8px;
    padding:0 14px;border-bottom:1px solid #223049;overflow:hidden}}
  .bar span.dotc{{width:12px;height:12px;border-radius:50%;flex:0 0 auto}}
  .r{{background:#ff5f57}} .y{{background:#febc2e}} .g{{background:#28c840}}
  .bar .t{{margin-left:12px;color:#8ba0bd;font-size:13px;white-space:nowrap;overflow:hidden;
    text-overflow:ellipsis}}
  .body{{flex:1;padding:18px 20px;overflow:hidden;font-family:'SF Mono',Menlo,Consolas,monospace;
    font-size:14.5px;line-height:1.55;white-space:pre-wrap}}
  .prompt{{color:#6fe09a}} .cmd{{color:#e6edf6}} .out{{color:#9db3d0}}
  .cursor{{display:inline-block;width:9px;height:18px;background:#7db4ff;vertical-align:-3px;
    animation:blink 1s steps(1) infinite}} @keyframes blink{{50%{{opacity:0}}}}
</style></head><body>
<div class='stage'>
  <div class='title'><h1>{_html.escape(title)}</h1><p>{_html.escape(subtitle)}</p></div>
  <div class='term'><div class='bar'><span class='dotc r'></span><span class='dotc y'></span><span class='dotc g'></span>
    <span class='t'>{_html.escape(workspace.name)} — demo</span></div>
    <div class='body' id='b'><span class='cursor' id='cur'></span></div></div>
</div>
<script>
const SEG = {data};
const SECONDS = {max(seconds, 12)};
const body = document.getElementById('b'), cur = document.getElementById('cur');
function line(cls, txt){{ const s=document.createElement('span'); s.className=cls;
  s.textContent=txt; body.insertBefore(s, cur); body.scrollTop=body.scrollHeight; return s; }}
const sleep = (ms)=>new Promise(r=>setTimeout(r,ms));
// pace so the whole run roughly fills SECONDS
let chars=0, lines=0; SEG.forEach(s=>{{chars+=('$ '+s.cmd).length; lines+=(s.output? s.output.split('\\n').length:0)+1;}});
const budget=SECONDS*1000-1500; const typeMs=Math.max(18,Math.min(60,budget*0.45/Math.max(chars,1)));
const lineMs=Math.max(60,Math.min(240,budget*0.5/Math.max(lines,1)));
async function run(){{
  for(const seg of SEG){{
    const p=line('prompt','$ '); const c=line('cmd','');
    for(const ch of seg.cmd){{ c.textContent+=ch; await sleep(typeMs); }}
    line('cmd','\\n'); await sleep(320);
    if(seg.output){{ for(const ol of seg.output.split('\\n')){{ line('out', ol+'\\n'); await sleep(lineMs); }} }}
    line('out','\\n'); await sleep(500);
  }}
}}
run();
</script></body></html>"""
    demo_html = workspace / "_demo_terminal.html"
    demo_html.write_text(page)
    port = _free_port()
    proc = subprocess.Popen(
        ["python3", "-m", "http.server", str(port)], cwd=workspace,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(20):
        if _port_open(port):
            break
        time.sleep(0.3)
    return proc, f"http://localhost:{port}/_demo_terminal.html"


async def _record_watch(url: str, seconds: float) -> Path:
    """Record a self-playing page via an agent that simply watches for the duration.

    Uses the agent-driven session (which reliably flushes the video file, unlike a
    manual start/kill). The agent only presses End periodically to keep the newest
    terminal output in view; it does not click anything.
    """
    out_dir = config.DEMO_DIR / f"rec-{int(time.time())}"
    out_dir.mkdir(parents=True, exist_ok=True)
    browser = Browser(
        headless=True,
        record_video_dir=str(out_dir),
        record_video_size={"width": 1280, "height": 720},
        window_size={"width": 1280, "height": 720},
    )
    watch = int(seconds) + 4
    task = (
        f"Go to {url} . An automated terminal demo is playing on this page. "
        f"Do NOT click links or navigate elsewhere and do NOT type anything. Your only job "
        f"is to keep watching so it can be recorded: about every 8 seconds press the 'End' "
        f"key (to keep the newest output visible), otherwise just wait. Keep doing this until "
        f"at least {watch} seconds have elapsed, then report 'done'."
    )
    agent = Agent(task=task, llm=make_llm(), browser=browser, use_vision=True)
    streamer = asyncio.create_task(live.stream(browser, "Recording terminal demo video"))
    try:
        await agent.run(max_steps=max(14, watch // 6))
    finally:
        streamer.cancel()
        live.clear()
        try:
            await browser.kill()
        except Exception:
            pass
    await asyncio.sleep(2)
    videos = [p for ext in ("*.mp4", "*.webm") for p in out_dir.glob(ext)]
    videos.sort(key=lambda p: p.stat().st_size, reverse=True)
    if not videos:
        raise RecordError("no video file was produced by the terminal recording")
    return videos[0]


async def _record_selfplaying(url: str, seconds: float) -> Path:
    """Open a self-animating page and record it for a fixed duration (no agent)."""
    out_dir = config.DEMO_DIR / f"rec-{int(time.time())}"
    out_dir.mkdir(parents=True, exist_ok=True)
    browser = Browser(
        headless=True,
        record_video_dir=str(out_dir),
        record_video_size={"width": 1280, "height": 720},
        window_size={"width": 1280, "height": 720},
    )
    try:
        await browser.start()
        page = await browser.new_page(url)
        await asyncio.sleep(seconds + 2.5)  # let the animation play out
        _ = page
    finally:
        try:
            await browser.kill()
        except Exception:
            pass
    await asyncio.sleep(2)
    videos = [p for ext in ("*.mp4", "*.webm") for p in out_dir.glob(ext)]
    videos.sort(key=lambda p: p.stat().st_size, reverse=True)
    if not videos:
        raise RecordError("no video file produced by the self-playing recording")
    return videos[0]


async def _record_browser(url: str, plan: dict, seconds: float, is_app: bool) -> Path:
    out_dir = config.DEMO_DIR / f"rec-{int(time.time())}"
    out_dir.mkdir(parents=True, exist_ok=True)
    browser = Browser(
        headless=True,
        record_video_dir=str(out_dir),
        record_video_size={"width": 1280, "height": 720},
        window_size={"width": 1280, "height": 720},
    )
    steps = "\n".join(f"{i+1}. {s}" for i, s in enumerate(plan.get("walkthrough", [])))
    if is_app:
        task = (
            f"Go to {url} . This is the project being demoed. Perform these actions "
            f"smoothly and unhurriedly, pausing ~2 seconds between each so a viewer can "
            f"follow along:\n{steps}\n\nAfter the last step, slowly scroll back to the top. "
            f"Spend at least {int(seconds)+5} seconds total. Do not navigate to any other site."
        )
    else:
        task = (
            f"Go to {url} . Slowly scroll from the very top all the way to the bottom of the "
            f"page and back, pausing briefly so the text is readable. Spend at least "
            f"{int(seconds)+5} seconds total. Do not click links or navigate elsewhere."
        )
    agent = Agent(task=task, llm=make_llm(), browser=browser, use_vision=True)
    streamer = asyncio.create_task(
        live.stream(browser, "Recording demo walkthrough" if is_app else "Recording README walkthrough")
    )
    try:
        await agent.run(max_steps=max(20, len(plan.get("walkthrough", [])) + 12))
    finally:
        streamer.cancel()
        live.clear()
        try:
            await browser.kill()
        except Exception:
            pass
    await asyncio.sleep(2)  # let the recorder flush the video file
    videos = [p for ext in ("*.mp4", "*.webm") for p in out_dir.glob(ext)]
    videos.sort(key=lambda p: p.stat().st_size, reverse=True)
    if not videos:
        raise RecordError("no video file was produced by the recording session")
    return videos[0]


def _serve(workspace: Path, page_file: str) -> tuple[subprocess.Popen, str]:
    port = _free_port()
    proc = subprocess.Popen(
        ["python3", "-m", "http.server", str(port)], cwd=str(workspace.resolve()),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(20):
        if _port_open(port):
            break
        time.sleep(0.3)
    return proc, f"http://localhost:{port}/{page_file}"


async def record_demo(workspace: Path, plan: dict, seconds: float) -> Path:
    """Record and return a silent demo video.

    Web app  -> vision agent clicks/types through the running UI.
    CLI/lib  -> run the real commands and record a self-playing animated terminal
                that streams the real output across the full clip (no early freeze).
    Neither  -> README scroll-through.
    """
    proc, url = _start_app(workspace)
    if url is not None:
        try:
            return await _record_browser(url, plan, seconds, is_app=True)
        finally:
            _stop(proc)

    cli_name, _ = termcast.detect_cli(workspace)
    if cli_name:
        log.info("CLI project; building animated terminal cast of real output")
        page = termcast.build_cast_page(
            workspace, plan.get("title_card", workspace.name), seconds
        )
        term_proc, term_url = _serve(workspace, page)
        try:
            return await _record_watch(term_url, seconds)
        finally:
            _stop(term_proc)

    log.info("no web app or CLI detected; recording README walkthrough instead")
    fb_proc, fb_url = _fallback_page(workspace, plan)
    try:
        return await _record_browser(fb_url, plan, seconds, is_app=False)
    finally:
        _stop(fb_proc)


def _fallback_page(workspace: Path, plan: dict) -> tuple[subprocess.Popen, str]:
    """Serve a styled README page for non-web, non-CLI projects."""
    readme = workspace / "README.md"
    md = readme.read_text() if readme.exists() else plan.get("narration", "")
    title = plan.get("title_card", workspace.name)
    html = f"""<!DOCTYPE html><html><head><meta charset='utf-8'><title>{_html.escape(title)}</title>
<script src='https://cdn.jsdelivr.net/npm/marked/marked.min.js'></script>
<style>body{{margin:0;background:#0b0f17;color:#e6edf6;font:18px/1.7 -apple-system,Segoe UI,Roboto,sans-serif}}
.hero{{height:100vh;display:flex;align-items:center;justify-content:center;text-align:center;
background:linear-gradient(135deg,#12203b,#0b0f17)}}.hero h1{{font-size:56px;margin:0;padding:0 40px}}
.content{{max-width:820px;margin:0 auto;padding:60px 32px}}h1,h2,h3{{color:#8fbaff}}
code,pre{{background:#141b28;border-radius:8px;padding:.2em .4em}}pre{{padding:16px;overflow:auto}}</style>
</head><body>
<div class='hero'><h1>{_html.escape(title)}</h1></div>
<div class='content' id='c'></div>
<script>document.getElementById('c').innerHTML = marked.parse({json.dumps(md)});</script>
</body></html>"""
    demo_html = workspace / "_demo_page.html"
    demo_html.write_text(html)
    return _serve(workspace, "_demo_page.html")
