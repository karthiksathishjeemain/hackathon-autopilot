"""SQLite-backed state for the pipeline.

Each hackathon moves through:
discovered -> qualified -> building -> built -> submitting -> submitted
with `failed` / `skipped` / `paused` as terminal or waiting states.
Crashes resume from the persisted state instead of restarting the cycle.
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config

STATES = (
    "discovered",
    "qualified",
    "building",
    "built",
    "demoing",
    "demoed",
    "ready",
    "submitting",
    "submitted",
    "failed",
    "skipped",
    "paused",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS hackathons (
    url TEXT PRIMARY KEY,
    title TEXT,
    state TEXT NOT NULL DEFAULT 'discovered',
    deadline_utc TEXT,
    brief_json TEXT,
    workspace_dir TEXT,
    repo_url TEXT,
    deploy_url TEXT,
    demo_video_path TEXT,
    demo_video_url TEXT,
    proof_screenshot TEXT,
    failure_reason TEXT,
    retries INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cycle_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    summary TEXT
);
CREATE TABLE IF NOT EXISTS chat_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_url TEXT NOT NULL,
    role TEXT NOT NULL,            -- 'user' | 'assistant' | 'system'
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_project ON chat_log (project_url, id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


_MIGRATIONS = {
    "demo_video_path": "ALTER TABLE hackathons ADD COLUMN demo_video_path TEXT",
    "demo_video_url": "ALTER TABLE hackathons ADD COLUMN demo_video_url TEXT",
}


def _migrate(conn) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(hackathons)").fetchall()}
    for col, ddl in _MIGRATIONS.items():
        if col not in cols:
            conn.execute(ddl)


@contextmanager
def connect():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    _migrate(conn)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert_discovered(url: str, title: str, deadline_utc: str | None) -> bool:
    """Insert a newly discovered hackathon. Returns False if already known."""
    with connect() as conn:
        row = conn.execute("SELECT url FROM hackathons WHERE url = ?", (url,)).fetchone()
        if row:
            return False
        conn.execute(
            "INSERT INTO hackathons (url, title, deadline_utc, state, created_at, updated_at)"
            " VALUES (?, ?, ?, 'discovered', ?, ?)",
            (url, title, deadline_utc, _now(), _now()),
        )
        return True


def set_state(url: str, state: str, **fields) -> None:
    assert state in STATES, f"unknown state {state}"
    cols, vals = ["state = ?", "updated_at = ?"], [state, _now()]
    for key, value in fields.items():
        if key == "brief":
            key, value = "brief_json", json.dumps(value)
        cols.append(f"{key} = ?")
        vals.append(value)
    vals.append(url)
    with connect() as conn:
        conn.execute(f"UPDATE hackathons SET {', '.join(cols)} WHERE url = ?", vals)


def bump_retries(url: str) -> int:
    with connect() as conn:
        conn.execute(
            "UPDATE hackathons SET retries = retries + 1, updated_at = ? WHERE url = ?",
            (_now(), url),
        )
        row = conn.execute("SELECT retries FROM hackathons WHERE url = ?", (url,)).fetchone()
        return row["retries"]


def get(url: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM hackathons WHERE url = ?", (url,)).fetchone()
        return _to_dict(row) if row else None


def in_state(*states: str) -> list[dict]:
    marks = ",".join("?" for _ in states)
    with connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM hackathons WHERE state IN ({marks}) ORDER BY updated_at", states
        ).fetchall()
        return [_to_dict(r) for r in rows]


def _to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["brief"] = json.loads(d["brief_json"]) if d.get("brief_json") else None
    return d


def add_chat(project_url: str, role: str, content: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO chat_log (project_url, role, content, created_at) VALUES (?, ?, ?, ?)",
            (project_url, role, content, _now()),
        )


def get_chat(project_url: str, limit: int = 50) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT role, content, created_at FROM chat_log WHERE project_url = ?"
            " ORDER BY id DESC LIMIT ?",
            (project_url, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]


def clear_chat(project_url: str) -> None:
    """Delete the complete chat history for one project."""
    with connect() as conn:
        conn.execute("DELETE FROM chat_log WHERE project_url = ?", (project_url,))


def start_cycle() -> int:
    with connect() as conn:
        cur = conn.execute("INSERT INTO cycle_log (started_at) VALUES (?)", (_now(),))
        return cur.lastrowid


def finish_cycle(cycle_id: int, summary: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE cycle_log SET finished_at = ?, summary = ? WHERE id = ?",
            (_now(), summary, cycle_id),
        )
