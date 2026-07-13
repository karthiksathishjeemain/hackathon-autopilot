"""Build docs/loop.gif: an animated walkthrough of the autopilot loop.

Each frame highlights one part of the flow diagram (everything else dims) with
a caption bar narrating the step. Frames are rasterized with rsvg-convert
(brew install librsvg) and stitched with ffmpeg.

Run:  .venv/bin/python scripts/make_loop_gif.py
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "loop.gif"
WORK = Path("/tmp/loopgif")

GROUPS = ["trigger", "ideas", "orch", "loopback", "scout", "qualify", "build",
          "demo", "submit", "fail", "bottom", "notify"]

# (caption, stack line, groups at full opacity)
FRAMES = [
    ("Every few hours, launchd wakes the loop.",
     "launchd \u00b7 Python \u00b7 SQLite state machine",
     ["trigger", "orch"]),
    ("The scout browses Devpost like a human and extracts each hackathon's rules.",
     "browser-use \u00b7 Claude vision (Anthropic) \u00b7 pydantic structured output",
     ["scout"]),
    ("An LLM judges eligibility against your participant profile.",
     "Anthropic Claude API \u00b7 strict JSON verdicts",
     ["qualify"]),
    ("Your only job: jot ideas into IDEAS.md \u2014 the loop builds whichever fits each hackathon.",
     "IDEAS.md idea backlog \u00b7 matched to the theme at build time",
     ["ideas", "build"]),
    ("cursor-agent writes the project, verifies it, and publishes the repo.",
     "Cursor CLI (cursor-agent) \u00b7 verify.sh loop \u00b7 git + gh CLI",
     ["build"]),
    ("It records a demo narrated in your cloned voice and uploads it to YouTube.",
     "Claude script \u00b7 ElevenLabs voice clone \u00b7 browser-use recording \u00b7 ffmpeg",
     ["demo"]),
    ("A browser agent fills and submits the Devpost form.",
     "browser-use \u00b7 persistent logged-in Chrome profile",
     ["submit"]),
    ("\u2026and the loop closes: next project, next cycle, forever.",
     "crash-safe: every step checkpointed to SQLite",
     ["trigger", "orch", "loopback"]),
    ("If anything fails, an AgentMail email lands on your phone with what broke.",
     "AgentMail API \u00b7 macOS notifications (osascript)",
     ["fail", "notify"]),
    ("Meanwhile: a live dashboard with a chat agent for every project.",
     "Python stdlib HTTP server \u00b7 OpenAI tool-calling agent \u00b7 live JPEG stream",
     ["bottom"]),
    ("Hackathon Autopilot \u2014 one loop from discovery to submission.",
     "Python \u00b7 browser-use \u00b7 Anthropic \u00b7 OpenAI \u00b7 ElevenLabs \u00b7 AgentMail \u00b7 Cursor CLI \u00b7 SQLite \u00b7 ffmpeg \u00b7 launchd",
     GROUPS),
]

TEMPLATE = """<svg xmlns="http://www.w3.org/2000/svg" width="1640" height="960" viewBox="0 0 1640 960" font-family="-apple-system, 'Helvetica Neue', Arial, sans-serif">
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#5c5648"/>
    </marker>
    <marker id="arrl" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#0e6e6e"/>
    </marker>
    <marker id="arrh" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#b4533a"/>
    </marker>
  </defs>
  <style>
    .h1   { font-size:26px; font-weight:800; fill:#1f1d1a; font-family: Georgia, 'Times New Roman', serif; }
    .bt   { font-size:13px; font-weight:700; fill:#1f1d1a; }
    .bs   { font-size:11.5px; fill:#3d382f; }
    .m    { font-size:10px; fill:#8a7f6d; font-family: Menlo, 'SF Mono', monospace; }
    .lab  { font-size:10.5px; fill:#6b6257; }
    .labl { font-size:11px; font-weight:700; fill:#0e6e6e; }
    .labh { font-size:10.5px; font-weight:600; fill:#b4533a; }
    .pill { font-size:10.5px; font-weight:600; }
    .card { fill:#ffffff; stroke:#e2dbcd; stroke-width:1.5; }
    .flow { stroke:#5c5648; stroke-width:1.6; fill:none; }
    .loop { stroke:#0e6e6e; stroke-width:2.6; fill:none; }
    .hum  { stroke:#b4533a; stroke-width:1.6; fill:none; stroke-dasharray:5 4; }
    .tie  { stroke:#c9c0b0; stroke-width:1.2; fill:none; }
    .wh   { font-size:12.5px; font-weight:700; fill:#ffffff; }
    __CSS__
  </style>

  <rect width="1640" height="960" fill="#faf7f2"/>
  <text x="60" y="52" class="h1">Hackathon Autopilot &#8212; the loop</text>

  <g id="trigger">
    <rect x="60" y="120" width="230" height="54" rx="9" class="card"/>
    <text x="175" y="142" class="bt" text-anchor="middle">launchd schedule</text>
    <text x="175" y="160" class="lab" text-anchor="middle">wakes the loop every few hours</text>
    <path class="flow" d="M 175 174 L 175 224" marker-end="url(#arr)"/>
  </g>

  <g id="ideas">
    <rect x="434" y="120" width="330" height="54" rx="9" fill="#fdf6e9" stroke="#8a5f14" stroke-width="1.5"/>
    <text x="599" y="142" class="bt" text-anchor="middle" fill="#8a5f14">IDEAS.md &#8212; your idea backlog</text>
    <text x="599" y="160" class="lab" text-anchor="middle">the only file you touch; the loop builds the best match</text>
    <path class="flow" d="M 599 174 L 599 224" marker-end="url(#arr)"/>
  </g>

  <g id="orch">
    <rect x="60" y="226" width="790" height="74" rx="9" fill="#1f1d1a"/>
    <text x="455" y="258" class="wh" text-anchor="middle" font-size="14">ORCHESTRATOR &#8212; run_cycle()</text>
    <text x="455" y="280" text-anchor="middle" font-size="11.5" fill="#cfc8bb">resume unfinished &#8594; discover new &#8594; advance each project &#8594; contain failures</text>
    <ellipse cx="1490" cy="224" rx="90" ry="14" fill="#ffffff" stroke="#e2dbcd" stroke-width="1.5"/>
    <path d="M 1400 224 L 1400 286 A 90 14 0 0 0 1580 286 L 1580 224" fill="#ffffff" stroke="#e2dbcd" stroke-width="1.5"/>
    <ellipse cx="1490" cy="224" rx="90" ry="14" fill="#ffffff" stroke="#e2dbcd" stroke-width="1.5"/>
    <text x="1490" y="254" class="bt" text-anchor="middle">SQLite</text>
    <text x="1490" y="272" class="m" text-anchor="middle">data/autopilot.db</text>
    <path class="flow" d="M 852 258 L 1398 258" marker-start="url(#arr)" marker-end="url(#arr)"/>
    <text x="1125" y="250" class="lab" text-anchor="middle">state written after every step (crash-safe)</text>
  </g>

  <g id="loopback">
    <path class="loop" d="M 1470 356 L 1470 326 L 460 326 L 460 304" marker-end="url(#arrl)"/>
    <text x="965" y="318" class="labl" text-anchor="middle">&#8635; and again &#8212; next project, next cycle, forever</text>
  </g>

  <g id="scout">
    <path class="flow" d="M 150 300 L 150 352" marker-end="url(#arr)"/>
    <rect x="60" y="356" width="260" height="120" rx="9" class="card"/>
    <rect x="60" y="356" width="260" height="30" rx="9" fill="#0e6e6e"/><rect x="60" y="374" width="260" height="12" fill="#0e6e6e"/>
    <text x="74" y="376" class="wh">&#9312; SCOUT</text>
    <text x="306" y="376" class="m" fill="#cfe6e2" text-anchor="end">scout.py</text>
    <text x="190" y="416" class="bs" text-anchor="middle">browses Devpost like a human</text>
    <text x="190" y="436" class="bs" text-anchor="middle">extracts a structured brief</text>
    <line x1="133" y1="476" x2="133" y2="530" class="tie"/>
    <rect x="88" y="530" width="90" height="24" rx="12" fill="#fbeeea" stroke="#b4533a"/>
    <text x="133" y="546" class="pill" fill="#b4533a" text-anchor="middle">Anthropic</text>
    <line x1="240" y1="476" x2="240" y2="530" class="tie"/>
    <rect x="188" y="530" width="104" height="24" rx="12" fill="#f1ede6" stroke="#8a7f6d"/>
    <text x="240" y="546" class="pill" fill="#6b6257" text-anchor="middle">browser-use</text>
    <rect x="60" y="624" width="92" height="22" rx="11" fill="#eef4f2" stroke="#0e6e6e"/><text x="106" y="639" class="pill" fill="#0e6e6e" text-anchor="middle">discovered</text>
  </g>

  <g id="qualify">
    <path class="flow" d="M 320 416 L 378 416" marker-end="url(#arr)"/>
    <rect x="380" y="356" width="260" height="120" rx="9" class="card"/>
    <rect x="380" y="356" width="260" height="30" rx="9" fill="#3c6e8f"/><rect x="380" y="374" width="260" height="12" fill="#3c6e8f"/>
    <text x="394" y="376" class="wh">&#9313; QUALIFY</text>
    <text x="626" y="376" class="m" fill="#d3e2ec" text-anchor="end">rules_filter.py</text>
    <text x="510" y="416" class="bs" text-anchor="middle">hard gates + LLM verdict</text>
    <text x="510" y="436" class="bs" text-anchor="middle">against your participant profile</text>
    <line x1="510" y1="476" x2="510" y2="530" class="tie"/>
    <rect x="465" y="530" width="90" height="24" rx="12" fill="#fbeeea" stroke="#b4533a"/>
    <text x="510" y="546" class="pill" fill="#b4533a" text-anchor="middle">Anthropic</text>
    <path class="flow" d="M 152 635 L 168 635" marker-end="url(#arr)"/>
    <rect x="170" y="624" width="80" height="22" rx="11" fill="#eef4f2" stroke="#0e6e6e"/><text x="210" y="639" class="pill" fill="#0e6e6e" text-anchor="middle">qualified</text>
  </g>

  <g id="build">
    <path class="flow" d="M 640 416 L 698 416" marker-end="url(#arr)"/>
    <rect x="700" y="356" width="260" height="120" rx="9" class="card"/>
    <rect x="700" y="356" width="260" height="30" rx="9" fill="#8a5f14"/><rect x="700" y="374" width="260" height="12" fill="#8a5f14"/>
    <text x="714" y="376" class="wh">&#9314; BUILD</text>
    <text x="946" y="376" class="m" fill="#efe1c8" text-anchor="end">builder.py</text>
    <text x="830" y="416" class="bs" text-anchor="middle">cursor-agent writes the code</text>
    <text x="830" y="436" class="bs" text-anchor="middle">verify.sh loop &#183; publish repo</text>
    <line x1="765" y1="476" x2="765" y2="530" class="tie"/>
    <rect x="710" y="530" width="110" height="24" rx="12" fill="#f1ede6" stroke="#8a7f6d"/>
    <text x="765" y="546" class="pill" fill="#6b6257" text-anchor="middle">cursor-agent</text>
    <line x1="880" y1="476" x2="880" y2="530" class="tie"/>
    <rect x="840" y="530" width="80" height="24" rx="12" fill="#fbeeea" stroke="#b4533a"/>
    <text x="880" y="546" class="pill" fill="#b4533a" text-anchor="middle">GitHub</text>
    <path class="flow" d="M 250 635 L 266 635" marker-end="url(#arr)"/>
    <rect x="268" y="624" width="74" height="22" rx="11" fill="#eef4f2" stroke="#0e6e6e"/><text x="305" y="639" class="pill" fill="#0e6e6e" text-anchor="middle">building</text>
    <path class="flow" d="M 342 635 L 358 635" marker-end="url(#arr)"/>
    <rect x="360" y="624" width="52" height="22" rx="11" fill="#eef4f2" stroke="#0e6e6e"/><text x="386" y="639" class="pill" fill="#0e6e6e" text-anchor="middle">built</text>
  </g>

  <g id="demo">
    <path class="flow" d="M 960 416 L 1018 416" marker-end="url(#arr)"/>
    <rect x="1020" y="356" width="260" height="120" rx="9" class="card"/>
    <rect x="1020" y="356" width="260" height="30" rx="9" fill="#6d4d8f"/><rect x="1020" y="374" width="260" height="12" fill="#6d4d8f"/>
    <text x="1034" y="376" class="wh">&#9315; DEMO</text>
    <text x="1266" y="376" class="m" fill="#e2d8ec" text-anchor="end">demo.py</text>
    <text x="1150" y="416" class="bs" text-anchor="middle">script &#8594; your cloned voice &#8594; record</text>
    <text x="1150" y="436" class="bs" text-anchor="middle">ffmpeg &#8594; YouTube (unlisted)</text>
    <line x1="1063" y1="476" x2="1063" y2="530" class="tie"/>
    <rect x="1015" y="530" width="96" height="24" rx="12" fill="#fbeeea" stroke="#b4533a"/>
    <text x="1063" y="546" class="pill" fill="#b4533a" text-anchor="middle">ElevenLabs</text>
    <line x1="1163" y1="476" x2="1163" y2="530" class="tie"/>
    <rect x="1119" y="530" width="88" height="24" rx="12" fill="#fbeeea" stroke="#b4533a"/>
    <text x="1163" y="546" class="pill" fill="#b4533a" text-anchor="middle">Anthropic</text>
    <line x1="1254" y1="476" x2="1254" y2="530" class="tie"/>
    <rect x="1215" y="530" width="78" height="24" rx="12" fill="#fbeeea" stroke="#b4533a"/>
    <text x="1254" y="546" class="pill" fill="#b4533a" text-anchor="middle">YouTube</text>
    <path class="flow" d="M 412 635 L 428 635" marker-end="url(#arr)"/>
    <rect x="430" y="624" width="72" height="22" rx="11" fill="#eef4f2" stroke="#0e6e6e"/><text x="466" y="639" class="pill" fill="#0e6e6e" text-anchor="middle">demoing</text>
    <path class="flow" d="M 502 635 L 518 635" marker-end="url(#arr)"/>
    <rect x="520" y="624" width="66" height="22" rx="11" fill="#eef4f2" stroke="#0e6e6e"/><text x="553" y="639" class="pill" fill="#0e6e6e" text-anchor="middle">demoed</text>
  </g>

  <g id="submit">
    <path class="flow" d="M 1280 416 L 1338 416" marker-end="url(#arr)"/>
    <rect x="1340" y="356" width="260" height="120" rx="9" class="card"/>
    <rect x="1340" y="356" width="260" height="30" rx="9" fill="#b4533a"/><rect x="1340" y="374" width="260" height="12" fill="#b4533a"/>
    <text x="1354" y="376" class="wh">&#9316; SUBMIT</text>
    <text x="1586" y="376" class="m" fill="#f2ddd6" text-anchor="end">submitter.py</text>
    <text x="1470" y="416" class="bs" text-anchor="middle">fills + submits the Devpost form</text>
    <text x="1470" y="436" class="bs" text-anchor="middle">saves a proof screenshot</text>
    <line x1="1372" y1="476" x2="1372" y2="530" class="tie"/>
    <rect x="1330" y="530" width="84" height="24" rx="12" fill="#fbeeea" stroke="#b4533a"/>
    <text x="1372" y="546" class="pill" fill="#b4533a" text-anchor="middle">Devpost</text>
    <line x1="1476" y1="476" x2="1476" y2="530" class="tie"/>
    <rect x="1424" y="530" width="104" height="24" rx="12" fill="#f1ede6" stroke="#8a7f6d"/>
    <text x="1476" y="546" class="pill" fill="#6b6257" text-anchor="middle">browser-use</text>
    <path class="flow" d="M 586 635 L 602 635" marker-end="url(#arr)"/>
    <rect x="604" y="624" width="56" height="22" rx="11" fill="#f6ead2" stroke="#8a5f14"/><text x="632" y="639" class="pill" fill="#8a5f14" text-anchor="middle">ready</text>
    <path class="flow" d="M 660 635 L 676 635" marker-end="url(#arr)"/>
    <rect x="678" y="624" width="84" height="22" rx="11" fill="#f6ead2" stroke="#8a5f14"/><text x="720" y="639" class="pill" fill="#8a5f14" text-anchor="middle">submitting</text>
    <path class="flow" d="M 762 635 L 778 635" marker-end="url(#arr)"/>
    <rect x="780" y="624" width="82" height="22" rx="11" fill="#e8f2e6" stroke="#3c7a3a"/><text x="821" y="639" class="pill" fill="#3c7a3a" text-anchor="middle">submitted</text>
  </g>

  <text x="60" y="612" class="m">state column lifecycle</text>

  <g id="fail">
    <rect x="900" y="624" width="64" height="22" rx="11" fill="#fbeeea" stroke="#b4533a"/><text x="932" y="639" class="pill" fill="#b4533a" text-anchor="middle">paused</text>
    <rect x="976" y="624" width="54" height="22" rx="11" fill="#fbeeea" stroke="#b4533a"/><text x="1003" y="639" class="pill" fill="#b4533a" text-anchor="middle">failed</text>
    <rect x="1042" y="624" width="66" height="22" rx="11" fill="#f1ede6" stroke="#8a7f6d"/><text x="1075" y="639" class="pill" fill="#8a7f6d" text-anchor="middle">skipped</text>
    <text x="1122" y="639" class="lab">&#8592; from any stage</text>
    <path class="hum" d="M 965 646 L 965 686 L 1190 686 L 1190 710" marker-end="url(#arrh)"/>
    <text x="1005" y="678" class="labh">failure or blocker &#8594; instant email</text>
  </g>

  <g id="bottom">
    <rect x="60" y="712" width="430" height="170" rx="9" class="card"/>
    <rect x="60" y="712" width="4" height="170" rx="2" fill="#0e6e6e"/>
    <text x="80" y="740" class="bt">browser.py &#8212; all web steps</text>
    <text x="80" y="764" class="bs">browser-use + Claude vision</text>
    <text x="80" y="784" class="bs">logged-in profile: Devpost &#183; GitHub &#183; YouTube</text>
    <text x="80" y="804" class="bs">powers stages &#9312; &#9315; &#9316;</text>
    <text x="80" y="836" class="m">live JPEG frame every 2s</text>
    <path class="flow" d="M 490 797 L 528 797" marker-end="url(#arr)"/>
    <text x="509" y="788" class="lab" text-anchor="middle">frames</text>
    <rect x="530" y="712" width="470" height="170" rx="9" class="card"/>
    <rect x="530" y="712" width="4" height="170" rx="2" fill="#8a5f14"/>
    <text x="550" y="740" class="bt">DASHBOARD &#183; localhost:8765</text>
    <text x="550" y="764" class="bs">project cards &#183; live view &#183; history</text>
    <text x="550" y="784" class="bs">per-project chat agent (OpenAI, 7 tools)</text>
    <text x="550" y="804" class="bs">chat can dispatch cursor-agent coding tasks</text>
    <text x="550" y="836" class="m">reads SQLite + live frames</text>
  </g>

  <g id="notify">
    <rect x="1040" y="712" width="300" height="170" rx="9" class="card"/>
    <rect x="1040" y="712" width="4" height="170" rx="2" fill="#b4533a"/>
    <text x="1060" y="740" class="bt">NOTIFICATIONS &#183; AgentMail</text>
    <text x="1060" y="764" class="bs" font-weight="700" fill="#b4533a">loop failed at anything? &#8594; email to you</text>
    <text x="1060" y="784" class="bs">with what broke + exactly how to help</text>
    <text x="1060" y="808" class="bs">daily 13:00 digest &#183; chat task results</text>
    <text x="1060" y="828" class="bs">macOS banner as backup</text>
    <circle cx="1490" cy="768" r="13" fill="none" stroke="#b4533a" stroke-width="2"/>
    <line x1="1490" y1="781" x2="1490" y2="818" stroke="#b4533a" stroke-width="2"/>
    <line x1="1470" y1="794" x2="1510" y2="794" stroke="#b4533a" stroke-width="2"/>
    <line x1="1490" y1="818" x2="1474" y2="842" stroke="#b4533a" stroke-width="2"/>
    <line x1="1490" y1="818" x2="1506" y2="842" stroke="#b4533a" stroke-width="2"/>
    <text x="1490" y="864" class="labh" text-anchor="middle">you (phone)</text>
    <path class="hum" d="M 1340 800 L 1468 800" marker-end="url(#arrh)"/>
    <text x="1404" y="792" class="labh" text-anchor="middle">email</text>
  </g>

  <rect x="0" y="884" width="1640" height="76" fill="#1f1d1a"/>
  <text x="820" y="915" text-anchor="middle" font-size="21" font-weight="700" fill="#faf7f2"
        font-family="Georgia, 'Times New Roman', serif">__CAPTION__</text>
  <text x="820" y="942" text-anchor="middle" font-size="13.5" font-weight="600" fill="#d9a94e"
        font-family="Menlo, 'SF Mono', monospace">__STACK__</text>
</svg>
"""


def make_frame_svg(caption: str, stack: str, active: list[str]) -> str:
    dimmed = [g for g in GROUPS if g not in active]
    css = ""
    if dimmed:
        css = ", ".join(f"#{g}" for g in dimmed) + " { opacity: 0.16; }"
    return (TEMPLATE.replace("__CSS__", css)
            .replace("__CAPTION__", caption)
            .replace("__STACK__", stack))


def render_frames() -> list[Path]:
    WORK.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, (caption, stack, active) in enumerate(FRAMES, 1):
        svg_path = WORK / f"frame{i:02d}.svg"
        svg_path.write_text(make_frame_svg(caption, stack, active))
        png_path = WORK / f"frame{i:02d}.png"
        subprocess.run(
            ["rsvg-convert", "-w", "1640", "-h", "960",
             "-o", str(png_path), str(svg_path)],
            check=True, capture_output=True,
        )
        paths.append(png_path)
        print(f"rendered {png_path.name}: {caption}")
    return paths


def build_gif(frames: list[Path]) -> None:
    lines = []
    for i, f in enumerate(frames):
        hold = 6.0 if i == len(frames) - 1 else 3.8
        lines.append(f"file '{f}'")
        lines.append(f"duration {hold}")
    lines.append(f"file '{frames[-1]}'")  # concat demuxer needs the last file repeated
    concat = WORK / "list.txt"
    concat.write_text("\n".join(lines) + "\n")

    # No downscale (frames are already rasterized at final size from vectors)
    # and no dithering: both blur small text on this flat-color design.
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
        "-vf",
        "split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=none",
        str(OUT),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    print(f"\nGIF written: {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    for tool in ("ffmpeg", "rsvg-convert"):
        if not shutil.which(tool):
            sys.exit(f"{tool} not found")
    build_gif(render_frames())
