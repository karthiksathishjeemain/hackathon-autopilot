"""Build an animated terminal "cast" for command-line projects.

Runs the project's real CLI commands, captures their actual output, and renders a
self-playing HTML terminal that types each command and streams its output line by
line. This gives a genuinely dynamic demo (motion across the whole clip) for CLI
projects that have no graphical UI, instead of a single static screen.
"""

import json
import logging
import os
import re
import subprocess
import tomllib
from pathlib import Path

log = logging.getLogger(__name__)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def detect_cli(workspace: Path) -> tuple[str | None, Path]:
    """Return (console_script_name, bin_dir) if this is a CLI project."""
    venv_bin = workspace / ".venv" / "bin"
    py = pyproj = workspace / "pyproject.toml"
    if pyproj.exists():
        try:
            data = tomllib.loads(pyproj.read_text())
            scripts = data.get("project", {}).get("scripts", {})
            if scripts:
                return next(iter(scripts)), venv_bin
        except Exception:
            pass
    _ = py
    # package.json bin
    pkg = workspace / "package.json"
    if pkg.exists():
        try:
            b = json.loads(pkg.read_text()).get("bin")
            if isinstance(b, str):
                return Path(b).name, workspace / "node_modules" / ".bin"
            if isinstance(b, dict) and b:
                return next(iter(b)), workspace / "node_modules" / ".bin"
        except Exception:
            pass
    return None, venv_bin


def _run(cmd: list[str], workspace: Path, timeout: int = 120) -> str:
    env = {**os.environ, "COLUMNS": "84", "NO_COLOR": "1", "TERM": "dumb"}
    try:
        proc = subprocess.run(
            cmd, cwd=str(workspace.resolve()), env=env,
            capture_output=True, text=True, timeout=timeout,
        )
    except Exception as e:
        return f"(command failed to run: {e})"
    out = (proc.stdout or "") + (proc.stderr or "")
    out = _ANSI_RE.sub("", out)
    # Drop noisy library warnings that clutter the demo.
    lines = [ln for ln in out.splitlines() if not ln.startswith("WARNING:")]
    return "\n".join(lines).rstrip()


def _pick_commands(name: str, bin_dir: Path, workspace: Path) -> list[tuple[str, str]]:
    """Return [(command_str, output_text)] scenes from the real CLI."""
    exe = (bin_dir / name).resolve()
    base = [str(exe)] if exe.exists() else [name]
    scenes: list[tuple[str, str]] = []

    help_out = _run(base + ["--help"], workspace)
    scenes.append((f"{name} --help", help_out))

    subcmds = _parse_subcommands(help_out)
    preferred = [c for c in ("demo", "run", "start", "build", "generate", "benchmark", "compare")
                 if c in subcmds]
    chosen = preferred or subcmds[:2]
    for sub in chosen:
        out = _run(base + [sub], workspace)
        if _looks_like_error(out):
            log.info("skipping '%s %s' (needs args / errored)", name, sub)
            continue
        scenes.append((f"{name} {sub}", out))
        if len(scenes) >= 3:  # help + up to 2 rich command scenes
            break
    return scenes


def _looks_like_error(out: str) -> bool:
    head = out[:400].lower()
    return (
        "usage:" in head
        or "error:" in head
        or "missing argument" in head
        or "missing option" in head
        or "no such" in head
        or out.strip() == ""
    )


def _parse_subcommands(help_text: str) -> list[str]:
    subs: list[str] = []
    in_cmds = False
    for line in help_text.splitlines():
        if re.match(r"\s*Commands:", line):
            in_cmds = True
            continue
        if in_cmds:
            m = re.match(r"\s+([a-zA-Z][\w-]+)\s", line)
            if m:
                subs.append(m.group(1))
            elif line.strip() == "":
                continue
    return subs


def build_cast_page(workspace: Path, title: str, target_seconds: float) -> str:
    """Create the animated terminal HTML in the workspace; return its filename."""
    name, bin_dir = detect_cli(workspace)
    if not name:
        raise ValueError("not a CLI project")
    scenes = _pick_commands(name, bin_dir, workspace)
    scenes = [(c, _shorten_paths(o, workspace)) for c, o in scenes]

    # Pace so the animation fills the full narration length (no early freeze).
    # Reserve fixed time for the inter-scene pauses, then split the remaining
    # budget between typing the commands and revealing output lines.
    total_chars = sum(len(c) for c, _ in scenes)
    total_lines = sum(o.count("\n") + 1 for _, o in scenes)
    pause_s = len(scenes) * 1.05  # per-scene pauses handled in JS
    budget = max(target_seconds - pause_s, 6.0)
    type_ms = _clamp(int(budget * 1000 * 0.22 / max(total_chars, 1)), 20, 120)
    remaining = budget * 1000 - type_ms * total_chars
    line_ms = _clamp(int(remaining / max(total_lines, 1)), 55, 1400)

    payload = json.dumps(
        {"scenes": [{"cmd": c, "out": o} for c, o in scenes],
         "typeMs": type_ms, "lineMs": line_ms, "title": title[:60], "name": name}
    )
    html = _PAGE.replace("__PAYLOAD__", payload)
    out_file = workspace / "_demo_cast.html"
    out_file.write_text(html)
    log.info("terminal cast: %d scenes, type=%dms line=%dms", len(scenes), type_ms, line_ms)
    return out_file.name


def _shorten_paths(text: str, workspace: Path) -> str:
    return text.replace(str(workspace), ".").replace(str(Path.home()), "~")


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, v))


_PAGE = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>demo</title>
<style>
  html,body{margin:0;height:100%;background:#0a0e16;font-family:-apple-system,Segoe UI,Roboto,sans-serif}
  .stage{height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:22px;padding:28px;box-sizing:border-box}
  .title{color:#cdd9ee;font-size:26px;font-weight:700;letter-spacing:.3px;text-align:center;opacity:.9}
  .title b{background:linear-gradient(90deg,#6aa6ff,#a98bff);-webkit-background-clip:text;background-clip:text;color:transparent}
  .term{width:min(1080px,94vw);height:74vh;background:#0d1420;border:1px solid #1e2a40;border-radius:12px;
    box-shadow:0 20px 60px rgba(0,0,0,.5);overflow:hidden;display:flex;flex-direction:column}
  .bar{height:38px;background:#131c2b;display:flex;align-items:center;padding:0 14px;gap:8px;border-bottom:1px solid #1e2a40}
  .dot{width:12px;height:12px;border-radius:50%}.r{background:#ff5f57}.y{background:#febc2e}.g{background:#28c840}
  .bar .name{color:#7d8ea8;font-size:13px;margin-left:10px;font-family:ui-monospace,Menlo,monospace}
  .body{flex:1;overflow:hidden;padding:16px 18px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
    font-size:15px;line-height:1.5;color:#d7e2f4;white-space:pre-wrap;word-break:break-word}
  .prompt{color:#4ec9b0}.dir{color:#6aa6ff}.cmd{color:#ffffff}
  .out{color:#c7d3e8}.box{color:#4a5group}.hl{color:#7fe0a2}.num{color:#e6c07b}
  .cursor{display:inline-block;width:9px;height:18px;background:#7fe0a2;vertical-align:-3px;animation:bl 1s steps(1) infinite}
  @keyframes bl{50%{opacity:0}}
</style></head>
<body><div class="stage">
  <div class="title" id="title"></div>
  <div class="term"><div class="bar"><span class="dot r"></span><span class="dot y"></span><span class="dot g"></span>
    <span class="name" id="tname"></span></div>
    <div class="body" id="body"></div></div>
</div>
<script>
const D = __PAYLOAD__;
document.getElementById('title').innerHTML = '<b>'+esc(D.title)+'</b>';
document.getElementById('tname').textContent = D.name + ' — demo';
const body = document.getElementById('body');
function esc(s){return (s||'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));}
const sleep = ms => new Promise(r=>setTimeout(r,ms));

function colorize(line){
  let h = esc(line);
  if(/[┏┓┗┛━┃┡┩│├┤╭╮╰╯─�='|+]/.test(line) && !/[A-Za-z]{4}/.test(line.replace(/[┏┓┗┛━┃┡┩│├┤╭╮╰╯─]/g,'')))
    return '<span style="color:#3f5170">'+h+'</span>';
  h = h.replace(/(\d+(?:\.\d+)?\s?(?:KB|MB|ms|x|%|fps|inferences\/sec)?)/g,'<span class="num">$1</span>');
  h = h.replace(/(✓|Yes|complete!|Arm64|Optimized|Summary)/g,'<span class="hl">$1</span>');
  h = h.replace(/(Step \d\/\d)/g,'<span class="dir">$1</span>');
  return '<span class="out">'+h+'</span>';
}

async function typeCmd(cmd){
  const pfx = '<span class="prompt">➜</span> <span class="dir">'+D.name+'</span> ';
  let shown='';
  for(const ch of cmd){ shown+=esc(ch);
    body.innerHTML += ''; render(pfx+'<span class="cmd">'+shown+'</span><span class="cursor"></span>');
    await sleep(D.typeMs);
  }
  commit(pfx+'<span class="cmd">'+esc(cmd)+'</span>');
}
let committed='';
function render(cur){ body.innerHTML = committed + cur + '\n'; body.scrollTop=body.scrollHeight; }
function commit(html){ committed += html + '\n'; body.innerHTML = committed; body.scrollTop=body.scrollHeight; }

async function playOut(out){
  for(const line of out.split('\n')){
    commit(colorize(line));
    // keep only the last ~28 lines visible to simulate a scrolling terminal
    const lines = committed.split('\n'); if(lines.length>60){ committed = lines.slice(-60).join('\n'); }
    await sleep(D.lineMs);
  }
  commit('');
}

async function run(){
  for(const sc of D.scenes){ await typeCmd(sc.cmd); await sleep(350); await playOut(sc.out); await sleep(700); }
  commit('<span class="prompt">➜</span> <span class="dir">'+D.name+'</span> <span class="cursor"></span>');
}
run();
</script></body></html>"""
