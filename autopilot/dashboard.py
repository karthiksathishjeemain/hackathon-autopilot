"""Local web dashboard for watching what the autopilot has built / is building.

Stdlib only (no extra deps). Reads the same SQLite state the pipeline writes.
Run:  .venv/bin/python dashboard.py   then open http://localhost:8765
"""

import html
import json
import re
import subprocess
import sys
import time
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import chat, config, db, email_notify, live

# The one-at-a-time submit-queue session started from the dashboard button.
_queue_proc: subprocess.Popen | None = None


def _queue_session_running() -> bool:
    return _queue_proc is not None and _queue_proc.poll() is None


def _start_queue_session() -> dict:
    global _queue_proc
    if _queue_session_running():
        return {"started": False, "reason": "a submission session is already running"}
    log_path = config.LOGS_DIR / f"submit-queue-{int(time.time())}.log"
    _queue_proc = subprocess.Popen(
        [sys.executable, "submit_queue.py"],
        cwd=config.PROJECT_ROOT,
        stdout=open(log_path, "w"),
        stderr=subprocess.STDOUT,
    )
    return {"started": True, "log": str(log_path)}

PORT = 8765
CAPTCHA_UI_REENABLE_ON = date(2026, 7, 14)


def _captcha_ui_enabled() -> bool:
    """Temporarily hide/disable CAPTCHA controls until the requested date."""
    return date.today() >= CAPTCHA_UI_REENABLE_ON


def _without_captcha_messages(text: str | None) -> str | None:
    """Suppress stale submission/CAPTCHA errors while its UI is disabled."""
    if not text or _captcha_ui_enabled():
        return text
    parts = [part.strip() for part in text.split(";")]
    hidden_terms = ("captcha", "submit error", "submission error")
    visible = [
        part for part in parts
        if not any(term in part.lower() for term in hidden_terms)
    ]
    return "; ".join(visible) or None

STATE_LABELS = {
    "discovered": "Discovered",
    "qualified": "Qualified",
    "building": "Building",
    "built": "Built",
    "demoing": "Recording demo",
    "demoed": "Demo ready",
    "ready": "Ready to submit",
    "submitting": "Submitting / Draft",
    "submitted": "Submitted",
    "paused": "Paused (needs you)",
    "failed": "Failed",
    "skipped": "Skipped",
}
ACTIVE_STATES = ("building", "built", "demoing", "demoed", "ready", "submitting", "qualified", "paused")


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


def _schedule_status() -> dict:
    """Whether the launchd loop is installed, and interval, best-effort."""
    label = "com.karthiksathish.hackathon-autopilot"
    installed = False
    try:
        out = subprocess.run(
            ["launchctl", "list"], capture_output=True, text=True, timeout=5
        ).stdout
        installed = label in out
    except Exception:
        pass
    interval_h = 12
    try:
        plist = (config.PROJECT_ROOT / "launchd" / f"{label}.plist").read_text()
        m = re.search(r"<key>StartInterval</key>\s*<integer>(\d+)</integer>", plist)
        if m:
            interval_h = int(m.group(1)) / 3600.0
    except Exception:
        pass
    return {"installed": installed, "interval_hours": interval_h}


def _current_cycle() -> dict:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT started_at, finished_at, summary FROM cycle_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return {"running": False, "last": None}
    return {
        "running": row["finished_at"] is None,
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "summary": _without_captcha_messages(row["summary"]),
    }


def _projects() -> list[dict]:
    rows = db.in_state(*STATE_LABELS.keys())
    out = []
    for r in rows:
        brief = r.get("brief") or {}
        hl = _hours_left(r.get("deadline_utc"))
        out.append(
            {
                "title": r["title"],
                "url": r["url"],
                "state": r["state"],
                "state_label": STATE_LABELS.get(r["state"], r["state"]),
                "theme": brief.get("theme_summary", ""),
                "prizes": brief.get("prizes_summary", ""),
                "repo_url": r.get("repo_url"),
                "deploy_url": r.get("deploy_url"),
                "demo_video_url": r.get("demo_video_url"),
                "deadline_utc": r.get("deadline_utc"),
                "hours_left": round(hl, 1) if hl is not None else None,
                "failure_reason": _without_captcha_messages(r.get("failure_reason")),
                "workspace_dir": r.get("workspace_dir"),
                "proof": Path(r["proof_screenshot"]).name if r.get("proof_screenshot") else None,
                "updated_at": r.get("updated_at"),
                "active": r["state"] in ACTIVE_STATES,
            }
        )
    order = {s: i for i, s in enumerate(
        ["ready", "building", "demoing", "submitting", "demoed", "built", "qualified",
         "paused", "submitted", "discovered", "failed", "skipped"])}
    out.sort(key=lambda p: (order.get(p["state"], 99), p["title"].lower()))
    return out


def _payload() -> dict:
    projects = _projects()
    counts: dict[str, int] = {}
    for p in projects:
        counts[p["state"]] = counts.get(p["state"], 0) + 1
    return {
        "projects": projects,
        "counts": counts,
        "schedule": _schedule_status(),
        "cycle": _current_cycle(),
        "dry_run": config.DRY_RUN,
        "captcha_queue": {
            "count": counts.get("ready", 0),
            "paused": counts.get("paused", 0),
            "email_configured": email_notify.is_configured(),
            "session_running": _queue_session_running(),
            "ui_enabled": _captcha_ui_enabled(),
        },
        "live": live.current(),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # quiet
        pass

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index"):
            self._send(200, "text/html; charset=utf-8", INDEX_HTML.encode())
        elif self.path.startswith("/api/projects"):
            self._send(200, "application/json", json.dumps(_payload()).encode())
        elif self.path.startswith("/api/live"):
            self._send(200, "application/json", json.dumps(live.current()).encode())
        elif self.path.startswith("/api/chat"):
            q = parse_qs(urlparse(self.path).query)
            url = (q.get("url") or [""])[0]
            payload = {
                "messages": db.get_chat(url) if url else [],
                "task_running": chat.task_running(url) if url else False,
            }
            self._send(200, "application/json", json.dumps(payload).encode())
        elif self.path.startswith("/proof/"):
            self._serve_proof(self.path[len("/proof/"):])
        elif self.path.startswith("/live/frame"):
            self._serve_live_frame()
        else:
            self._send(404, "text/plain", b"not found")

    def do_POST(self):
        if self.path.startswith("/api/submit-queue/start"):
            if not _captcha_ui_enabled():
                self._send(
                    503,
                    "application/json",
                    b'{"started":false,"reason":"submission controls temporarily disabled"}',
                )
                return
            self._send(200, "application/json", json.dumps(_start_queue_session()).encode())
        elif self.path.startswith("/api/chat"):
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode())
                url, message = body.get("url", ""), (body.get("message") or "").strip()
                if not url or not message:
                    self._send(400, "application/json", b'{"error":"url and message required"}')
                    return
                result = chat.handle_message(url, message[:2000])
                self._send(200, "application/json", json.dumps(result).encode())
            except Exception as e:
                self._send(500, "application/json",
                           json.dumps({"error": str(e)[:200]}).encode())
        else:
            self._send(404, "text/plain", b"not found")

    def do_DELETE(self):
        if self.path.startswith("/api/chat"):
            q = parse_qs(urlparse(self.path).query)
            url = (q.get("url") or [""])[0]
            if not url:
                self._send(400, "application/json", b'{"error":"url required"}')
                return
            db.clear_chat(url)
            self._send(200, "application/json", b'{"cleared":true}')
        else:
            self._send(404, "text/plain", b"not found")

    def _serve_live_frame(self):
        if live.FRAME.exists():
            try:
                self._send(200, "image/jpeg", live.FRAME.read_bytes())
                return
            except OSError:
                pass
        self._send(404, "text/plain", b"no live frame")

    def _serve_proof(self, name: str):
        # Only allow plain filenames from the logs dir.
        safe = Path(name).name
        fp = config.LOGS_DIR / safe
        if fp.exists() and fp.suffix.lower() == ".png":
            self._send(200, "image/png", fp.read_bytes())
        else:
            self._send(404, "text/plain", b"no screenshot")

    def _send(self, code: int, ctype: str, body: bytes):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Hackathon Autopilot</title>
<style>
  :root {
    --bg:#f6f5f1; --surface:#ffffff; --line:#e4e2da; --line2:#efede6;
    --ink:#23221d; --muted:#7d7a70; --faint:#a5a299;
    --accent:#31519f;
    --good:#2e7d4f; --good-tint:#eaf3ed;
    --warn:#8a5f14; --warn-tint:#f9f0dc;
    --bad:#b0392e; --bad-tint:#f9e9e6;
    --neutral-tint:#f0efe9;
  }
  * { box-sizing:border-box; }
  html { -webkit-font-smoothing:antialiased; }
  body { margin:0; background:var(--bg); color:var(--ink);
    font:14.5px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }
  a { color:var(--accent); }

  header { max-width:1060px; margin:0 auto; padding:34px 28px 18px;
    display:flex; align-items:baseline; justify-content:space-between; flex-wrap:wrap; gap:8px; }
  h1 { font-family:Georgia,"Times New Roman",serif; font-weight:600; font-size:26px;
    margin:0; letter-spacing:.1px; }
  .sub { color:var(--muted); font-size:13px; }
  .mode-tag { font-size:12px; font-weight:600; letter-spacing:.4px; padding:4px 10px;
    border-radius:4px; border:1px solid var(--line); background:var(--surface); color:var(--muted); }
  .mode-tag.live { color:var(--good); border-color:#cde0d4; background:var(--good-tint); }

  .wrap { max-width:1060px; margin:0 auto; padding:8px 28px 40px; }
  .rule { border:0; border-top:1px solid var(--line); margin:10px 0 22px; }

  /* status strip */
  .status-strip { background:var(--surface); border:1px solid var(--line); border-radius:8px;
    display:flex; flex-wrap:wrap; margin-bottom:18px; overflow:hidden; }
  .stat { padding:14px 20px; border-right:1px solid var(--line2); min-width:150px; flex:0 0 auto; }
  .stat:last-child { border-right:0; flex:1 1 240px; }
  .stat .k { color:var(--faint); font-size:11px; text-transform:uppercase; letter-spacing:.8px; }
  .stat .v { font-size:14.5px; margin-top:3px; font-weight:600; }
  .stat .v.small { font-size:12.5px; font-weight:400; color:var(--muted); line-height:1.45; }
  .dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:7px;
    vertical-align:1px; }
  .dot.on { background:var(--good); }
  .dot.off { background:var(--bad); }
  .dot.run { background:var(--accent); animation:pulse 1.4s infinite; }
  @keyframes pulse { 0%{opacity:.35} 50%{opacity:1} 100%{opacity:.35} }

  .counts { color:var(--muted); font-size:13px; margin-bottom:8px; }
  .counts b { color:var(--ink); font-weight:600; }
  .counts span { margin-right:14px; }

  .section-title { font-family:Georgia,serif; font-size:17px; font-weight:600;
    margin:30px 0 12px; }
  .section-title small { font-family:inherit; color:var(--faint); font-size:13px;
    font-weight:400; margin-left:8px; }

  /* state label: colored dot + small caps text, no pills */
  .state { font-size:11.5px; font-weight:700; text-transform:uppercase; letter-spacing:.7px;
    white-space:nowrap; }
  .state i { display:inline-block; width:8px; height:8px; border-radius:50%;
    margin-right:6px; vertical-align:0; }
  .st-work   { color:#3a5390; } .st-work i   { background:#3a5390; }
  .st-attn   { color:var(--warn); } .st-attn i { background:#c8922c; }
  .st-good   { color:var(--good); } .st-good i { background:var(--good); }
  .st-bad    { color:var(--bad); }  .st-bad i  { background:var(--bad); }
  .st-idle   { color:var(--faint); } .st-idle i { background:#c6c3ba; }

  /* in-progress cards */
  .card { background:var(--surface); border:1px solid var(--line); border-radius:8px;
    padding:18px 20px; margin-bottom:14px; }
  .card-top { display:flex; justify-content:space-between; gap:14px; align-items:baseline;
    flex-wrap:wrap; }
  .card h3 { margin:2px 0 0; font-size:16.5px; font-weight:650; line-height:1.35; }
  .theme { color:var(--muted); font-size:13.5px; margin-top:6px; max-width:72ch; }
  .meta { color:var(--faint); font-size:12.5px; margin-top:10px; }
  .meta b { color:var(--muted); font-weight:600; }
  .meta span { margin-right:16px; }
  .links { margin-top:10px; font-size:13px; }
  .links a { margin-right:14px; text-decoration:none; border-bottom:1px solid #c9d3ea; }
  .links a:hover { border-bottom-color:var(--accent); }
  .fail { border-left:3px solid #d8b25e; background:var(--warn-tint); color:var(--warn);
    padding:8px 12px; margin-top:12px; font-size:12.5px; border-radius:0 4px 4px 0; }
  .proof { margin-top:12px; }
  .proof img { width:100%; max-width:560px; border:1px solid var(--line); border-radius:6px; }

  /* history table */
  .table { background:var(--surface); border:1px solid var(--line); border-radius:8px;
    overflow:hidden; }
  .row { display:flex; gap:16px; align-items:baseline; padding:11px 18px;
    border-top:1px solid var(--line2); flex-wrap:wrap; }
  .row:first-child { border-top:0; }
  .row .state { flex:0 0 150px; }
  .row .t { flex:2 1 260px; font-weight:550; font-size:13.5px; }
  .row .why { flex:3 1 280px; color:var(--faint); font-size:12.5px;
    overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .row .go { flex:0 0 auto; font-size:12.5px; }
  .row .go a { text-decoration:none; margin-left:10px; }

  .empty { color:var(--muted); background:var(--surface); border:1px dashed var(--line);
    border-radius:8px; padding:34px; text-align:center; font-size:13.5px; }
  footer { color:var(--faint); font-size:12px; text-align:center; padding:26px;
    border-top:1px solid var(--line); margin-top:34px; }

  /* captcha banner */
  .captcha-banner { background:var(--warn-tint); border:1px solid #e5cf9a; border-radius:8px;
    padding:14px 18px; margin-bottom:18px; }
  .captcha-banner .big { font-weight:650; color:var(--warn); font-size:14.5px; }
  .captcha-banner .how { color:#6d6353; font-size:13px; margin-top:4px; max-width:90ch; }
  .captcha-banner code { background:#fff; border:1px solid #e5cf9a; padding:2px 7px;
    border-radius:4px; font-size:12px; color:var(--ink); }
  .solve-btn { display:inline-block; margin-top:10px; padding:9px 18px; border:0;
    border-radius:6px; background:#8a5f14; color:#fff; font:inherit; font-size:13.5px;
    font-weight:600; cursor:pointer; }
  .solve-btn:hover { background:#6f4c0f; }
  .solve-btn[disabled] { background:#c9b78d; cursor:default; }
  .solve-btn.small { padding:7px 14px; font-size:12.5px; margin-top:8px; }

  /* per-project chat */
  .chat { border-top:1px solid var(--line2); margin-top:16px; padding-top:12px; }
  .chat-head { display:flex; align-items:center; justify-content:space-between; margin-bottom:8px; }
  .chat-cap { font-size:11px; text-transform:uppercase; letter-spacing:.8px; color:var(--faint); }
  .chat-clear { border:0; background:transparent; color:var(--faint); padding:2px 4px;
    font:inherit; font-size:11px; cursor:pointer; }
  .chat-clear:hover { color:var(--bad); }
  .chat-log { max-height:230px; overflow-y:auto; display:flex; flex-direction:column; gap:6px; }
  .msg { font-size:13px; line-height:1.45; }
  .msg .bubble { display:inline-block; padding:6px 11px; border-radius:10px; max-width:88%;
    white-space:pre-wrap; word-break:break-word; text-align:left; }
  .msg.user { text-align:right; }
  .msg.user .bubble { background:#e8edf9; color:#2b3a63; border-radius:10px 10px 3px 10px; }
  .msg.assistant .bubble { background:var(--neutral-tint); color:var(--ink);
    border-radius:10px 10px 10px 3px; }
  .chat-busy { color:var(--faint); font-size:12px; margin-top:6px; }
  .chat-busy .dot { background:#c8922c; animation:pulse 1.3s infinite; }
  .chat-form { display:flex; gap:8px; margin-top:10px; }
  .chat-form input { flex:1; padding:8px 11px; border:1px solid var(--line); border-radius:6px;
    font:inherit; font-size:13px; background:#fff; color:var(--ink); }
  .chat-form input:focus { outline:none; border-color:var(--accent); }
  .chat-form button { padding:8px 16px; border:1px solid var(--line); border-radius:6px;
    background:var(--surface); color:var(--ink); font:inherit; font-size:13px; cursor:pointer; }
  .chat-form button:hover { border-color:var(--accent); color:var(--accent); }

  /* live box */
  .live-box { background:var(--surface); border:1px solid var(--line); border-radius:8px;
    padding:14px 18px 18px; margin-bottom:18px; }
  .live-head { display:flex; align-items:center; gap:9px; margin-bottom:12px; }
  .live-dot { width:9px; height:9px; border-radius:50%; background:var(--bad);
    animation:pulse 1.3s infinite; }
  .live-tag { font-size:11px; font-weight:800; letter-spacing:1.4px; color:var(--bad); }
  .live-label { font-size:13.5px; font-weight:600; color:var(--ink); }
  .live-box img { width:100%; max-width:720px; display:block; border:1px solid var(--line);
    border-radius:6px; background:#fff; }
</style>
</head>
<body>
<header>
  <div>
    <h1>Hackathon Autopilot</h1>
    <div class="sub" id="generated"></div>
  </div>
  <div class="mode-tag" id="mode"></div>
</header>
<div class="wrap">
  <hr class="rule"/>
  <div id="captchaBanner"></div>
  <div class="live-box" id="liveBox" style="display:none">
    <div class="live-head">
      <span class="live-dot"></span><span class="live-tag">LIVE</span>
      <span class="live-label" id="liveLabel"></span>
    </div>
    <img id="liveFrame" alt="what the agent sees right now"/>
  </div>
  <div class="status-strip" id="statusBar"></div>
  <div class="counts" id="counts"></div>
  <div id="activeSection"></div>
  <div id="restSection"></div>
</div>
<footer>Auto-refreshes every 10 seconds &middot; reads data/autopilot.db</footer>

<script>
const $ = (s) => document.querySelector(s);

function esc(s){ return (s||"").replace(/[&<>"']/g, c => (
  {"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c])); }

function fmtHours(h){
  if(h===null||h===undefined) return "unknown";
  if(h<0) return "closed";
  if(h<48) return h.toFixed(0)+"h left";
  return (h/24).toFixed(0)+"d left";
}

const TONES = {
  building:"work", demoing:"work", submitting:"work", qualified:"work",
  ready:"attn", paused:"attn",
  built:"good", demoed:"good", submitted:"good",
  failed:"bad",
  skipped:"idle", discovered:"idle",
};
function stateTag(p){
  return `<span class="state st-${TONES[p.state]||'idle'}"><i></i>${esc(p.state_label)}</span>`;
}
function linkList(p){
  const links = [`<a href="${esc(p.url)}" target="_blank">Devpost</a>`];
  if(p.repo_url) links.push(`<a href="${esc(p.repo_url)}" target="_blank">GitHub</a>`);
  if(p.deploy_url) links.push(`<a href="${esc(p.deploy_url)}" target="_blank">Live demo</a>`);
  if(p.demo_video_url) links.push(`<a href="${esc(p.demo_video_url)}" target="_blank">Demo video</a>`);
  return links;
}

function card(p){
  const fail = p.failure_reason ? `<div class="fail">${esc(p.failure_reason)}</div>` : "";
  const proof = p.proof ? `<div class="proof"><img src="/proof/${esc(p.proof)}" alt="submission proof"/></div>` : "";
  const theme = p.theme ? `<div class="theme">${esc(p.theme)}</div>` : "";
  return `<div class="card">
    <div class="card-top">
      ${stateTag(p)}
      <span class="sub">updated ${esc((p.updated_at||'').slice(0,16).replace('T',' '))}</span>
    </div>
    <h3>${esc(p.title)}</h3>
    ${theme}
    <div class="meta">
      <span>Deadline: <b>${fmtHours(p.hours_left)}</b></span>
      ${p.prizes ? `<span>Prize: <b>${esc(p.prizes.slice(0,48))}</b></span>`:''}
    </div>
    <div class="links">${linkList(p).join("")}</div>
    ${fail}
    ${proof}
    <div class="chat" data-url="${esc(p.url)}" data-state="${esc(p.state)}">
      <div class="chat-head">
        <div class="chat-cap">Talk to this project</div>
        <button type="button" class="chat-clear">Clear chat</button>
      </div>
      <div class="chat-log"></div>
      ${p.state==='ready' && window._captchaUiEnabled ? `<button class="solve-btn small" onclick="startQueueSession(this)"
        ${window._queueRunning?'disabled':''}>${window._queueRunning
          ? 'Session running — check the browser window'
          : 'Solve CAPTCHA & submit this now'}</button>` : ''}
      <div class="chat-busy" style="display:none"><span class="dot"></span>working on your request… you'll get an email when it's done</div>
      <form class="chat-form">
        <input type="text" placeholder="Ask me to change or explain something…" maxlength="2000"/>
        <button type="submit">Send</button>
      </form>
    </div>
  </div>`;
}

function row(p){
  const go = linkList(p).join("");
  return `<div class="row">
    ${stateTag(p)}
    <span class="t">${esc(p.title)}</span>
    <span class="why" title="${esc(p.failure_reason||'')}">${esc(p.failure_reason||'')}</span>
    <span class="go">${go}</span>
  </div>`;
}

async function load(){
  let d;
  try { d = await (await fetch("/api/projects")).json(); }
  catch(e){ return; }

  $("#generated").textContent = "Last updated " + d.generated_at;
  const mode = $("#mode");
  if(d.dry_run){
    mode.textContent = "Dry run — fills drafts, never final-submits";
    mode.classList.remove("live");
  } else {
    mode.textContent = "Live — submits automatically";
    mode.classList.add("live");
  }

  const q = d.captcha_queue || {count:0};
  window._queueRunning = !!q.session_running;
  window._captchaUiEnabled = !!q.ui_enabled;
  $("#captchaBanner").innerHTML = q.ui_enabled && q.count > 0 ? `
    <div class="captcha-banner">
      <div class="big">${q.count} submission${q.count>1?'s':''} waiting for your CAPTCHA</div>
      <div class="how">Everything is built, published and demoed — only the Devpost CAPTCHA
        needs a human. ${q.email_configured ? 'A daily email reminder is on.' :
        'Email reminders are OFF — add AGENTMAIL_API_KEY + EMAIL_TO to .env to get pinged on your phone.'}</div>
      <button class="solve-btn" onclick="startQueueSession(this)" ${q.session_running?'disabled':''}>
        ${q.session_running ? 'Session running — solve the CAPTCHA in the browser window' : 'Solve CAPTCHAs now'}
      </button>
    </div>` : "";

  const sch = d.schedule, cyc = d.cycle;
  const running = cyc.running;
  $("#statusBar").innerHTML = `
    <div class="stat">
      <div class="k">Automation</div>
      <div class="v"><span class="dot ${sch.installed?'on':'off'}"></span>
        ${sch.installed? 'Scheduled':'Not scheduled'}</div>
    </div>
    <div class="stat">
      <div class="k">Runs every</div>
      <div class="v">${sch.interval_hours} hours</div>
    </div>
    <div class="stat">
      <div class="k">Right now</div>
      <div class="v"><span class="dot ${running?'run':'on'}"></span>
        ${running? 'Cycle running…':'Idle'}</div>
    </div>
    ${q.ui_enabled ? `<div class="stat">
      <div class="k">CAPTCHA queue</div>
      <div class="v"><span class="dot ${q.count>0?'off':'on'}"></span>
        ${q.count>0? q.count+' waiting for you':'Clear'}</div>
    </div>` : ''}
    <div class="stat">
      <div class="k">Last cycle</div>
      <div class="v small">${esc(cyc.summary || 'no runs yet')}</div>
    </div>`;

  const counts = d.counts || {};
  $("#counts").innerHTML = Object.keys(counts).sort().map(k =>
    `<span><b>${counts[k]}</b> ${esc(k)}</span>`).join("");

  const active = d.projects.filter(p=>p.active);
  const rest = d.projects.filter(p=>!p.active);
  // Don't re-render the cards while the user is typing in a chat box.
  const focusedInside = document.activeElement &&
    document.activeElement.closest && document.activeElement.closest("#activeSection");
  if(!focusedInside){
    $("#activeSection").innerHTML = active.length
      ? `<div class="section-title">In progress</div>${active.map(card).join("")}`
      : `<div class="section-title">In progress</div>
         <div class="empty">Nothing in flight right now — the next scheduled run will look for new hackathons.</div>`;
    refreshChats();
  }
  $("#restSection").innerHTML = rest.length
    ? `<div class="section-title">History<small>${rest.length} hackathon${rest.length>1?'s':''} reviewed</small></div>
       <div class="table">${rest.map(row).join("")}</div>`
    : "";
}

function msgHtml(m){
  return `<div class="msg ${m.role==='user'?'user':'assistant'}">
    <span class="bubble">${esc(m.content)}</span></div>`;
}

async function refreshChats(){
  for(const box of document.querySelectorAll(".chat")){
    const url = box.getAttribute("data-url");
    let d;
    try { d = await (await fetch("/api/chat?url=" + encodeURIComponent(url))).json(); }
    catch(e){ continue; }
    const logEl = box.querySelector(".chat-log");
    const atBottom = logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 40;
    logEl.innerHTML = (d.messages||[]).map(msgHtml).join("");
    if(atBottom) logEl.scrollTop = logEl.scrollHeight;
    box.querySelector(".chat-busy").style.display = d.task_running ? "" : "none";
  }
}

document.addEventListener("click", async (ev) => {
  const btn = ev.target.closest(".chat-clear");
  if(!btn) return;
  const box = btn.closest(".chat");
  const url = box.getAttribute("data-url");
  btn.disabled = true;
  try {
    const r = await fetch("/api/chat?url=" + encodeURIComponent(url), {method:"DELETE"});
    if(!r.ok) throw new Error("clear failed");
    box.querySelector(".chat-log").innerHTML = "";
  } finally {
    btn.disabled = false;
  }
});

async function startQueueSession(btn){
  btn.disabled = true;
  btn.textContent = "Opening the browser session…";
  try {
    const r = await (await fetch("/api/submit-queue/start", {method:"POST"})).json();
    btn.textContent = r.started
      ? "Session running — solve the CAPTCHA in the browser window"
      : "Already running — check the browser window";
  } catch(e){
    btn.disabled = false;
    btn.textContent = "Solve CAPTCHAs now";
  }
}

document.addEventListener("submit", async (ev) => {
  const form = ev.target.closest(".chat-form");
  if(!form) return;
  ev.preventDefault();
  const box = form.closest(".chat");
  const input = form.querySelector("input");
  const text = input.value.trim();
  if(!text) return;
  input.value = "";
  const logEl = box.querySelector(".chat-log");
  logEl.insertAdjacentHTML("beforeend", msgHtml({role:"user", content:text}));
  logEl.scrollTop = logEl.scrollHeight;
  try {
    await fetch("/api/chat", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({url: box.getAttribute("data-url"), message: text}),
    });
  } catch(e){}
  refreshChats();
});
async function pollLive(){
  let s;
  try { s = await (await fetch("/api/live")).json(); }
  catch(e){ return; }
  const box = $("#liveBox");
  if(s.active){
    $("#liveLabel").textContent = s.label || "Browser agent working…";
    // Swap in the new frame only once it has loaded, so the box never flickers.
    const img = new Image();
    img.onload = () => { $("#liveFrame").src = img.src; };
    img.src = "/live/frame?ts=" + Date.now();
    box.style.display = "";
  } else {
    box.style.display = "none";
    $("#liveFrame").removeAttribute("src");
  }
}
load();
setInterval(load, 10000);
pollLive();
setInterval(pollLive, 2500);
setInterval(refreshChats, 5000);
</script>
</body>
</html>
"""


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Dashboard running at http://localhost:{PORT}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping dashboard")
        server.shutdown()


if __name__ == "__main__":
    main()
