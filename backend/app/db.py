"""Tiny SQLite layer: video library + shared terminology cache."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager

from .config import DB_PATH

_lock = threading.RLock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


_conn = _connect()


@contextmanager
def tx():
    with _lock:
        try:
            yield _conn
            _conn.commit()
        except Exception:
            _conn.rollback()
            raise


def init() -> None:
    with tx() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS videos (
                id TEXT PRIMARY KEY,
                path TEXT NOT NULL,
                name TEXT NOT NULL,
                size INTEGER,
                duration REAL,
                added_at REAL,
                status TEXT DEFAULT 'new',
                stage TEXT DEFAULT '',
                progress REAL DEFAULT 0,
                message TEXT DEFAULT '',
                error TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS terms (
                key TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                updated REAL
            );
            """
        )
        # Jobs left "running" by a previous crash/close can be resumed from cache.
        c.execute("UPDATE videos SET status='interrupted' WHERE status IN ('running','queued')")


def upsert_video(vid: str, path: str, name: str, size: int, duration: float | None) -> None:
    with tx() as c:
        c.execute(
            """INSERT INTO videos(id,path,name,size,duration,added_at) VALUES(?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET path=excluded.path, name=excluded.name""",
            (vid, path, name, size, duration, time.time()),
        )


def update_video(vid: str, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    with tx() as c:
        c.execute(f"UPDATE videos SET {cols} WHERE id=?", (*fields.values(), vid))


def get_video(vid: str) -> dict | None:
    with _lock:
        row = _conn.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
    return dict(row) if row else None


def list_videos() -> list[dict]:
    with _lock:
        rows = _conn.execute("SELECT * FROM videos ORDER BY added_at DESC").fetchall()
    return [dict(r) for r in rows]


def delete_video(vid: str) -> None:
    with tx() as c:
        c.execute("DELETE FROM videos WHERE id=?", (vid,))


def term_key(term: str) -> str:
    return " ".join(term.lower().split())


def get_term(term: str) -> dict | None:
    with _lock:
        row = _conn.execute("SELECT data FROM terms WHERE key=?", (term_key(term),)).fetchone()
    return json.loads(row["data"]) if row else None


def put_term(term: str, data: dict) -> None:
    with tx() as c:
        c.execute(
            "INSERT OR REPLACE INTO terms(key,data,updated) VALUES(?,?,?)",
            (term_key(term), json.dumps(data, ensure_ascii=False), time.time()),
        )
