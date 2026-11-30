"""Paths and user settings (stored in data/settings.json)."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("SOP_DATA_DIR", ROOT / "data")).resolve()
CACHE_DIR = DATA_DIR / "cache"
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "app.sqlite3"
SETTINGS_PATH = DATA_DIR / "settings.json"
FRONTEND_DIST = ROOT / "frontend" / "dist"

for _d in (DATA_DIR, CACHE_DIR, UPLOAD_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DEFAULT_SETTINGS: dict = {
    "settings_version": 2,
    # "gemini" (free tier API key from Google AI Studio) or "mock" (offline demo, no AI)
    "provider": "gemini",
    "gemini_api_key": "",
    # extra keys (ideally from different Google Cloud projects: keys in one project share quota)
    "gemini_backup_keys": [],
    # Model ids are editable in the UI because Google renames free models often.
    "analysis_model": "gemini-3.8-flash",
    "synthesis_model": "gemini-3.8-flash",
    "fallback_model": "gemini-3.5-flash-lite",
    "requests_per_minute": 5,
    "frames_per_call": 8,
    "request_timeout_s": 180,
    "zoom_pass": True,
    # faster-whisper model: tiny / base / small / medium / large-v3 (CPU: small is a good default)
    "stt_model": "small",
    "stt_language": "auto",  # auto / en / vi
    "web_search": True,
    "max_terms": 30,
    "scene_threshold": 0.08,
    "local_change_threshold": 18.0,
    "max_gap_s": 10.0,
}

_lock = threading.Lock()


def load_settings() -> dict:
    with _lock:
        data = {}
        if SETTINGS_PATH.exists():
            try:
                data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                data = {}
        if data and data.get("settings_version", 1) < 2:
            # v2 (2026-11-30): fewer, bigger requests for the free tier
            if data.get("frames_per_call") == 4:
                data["frames_per_call"] = 8
            if data.get("requests_per_minute") == 8:
                data["requests_per_minute"] = 5
        merged = {**DEFAULT_SETTINGS, **data}
        if os.environ.get("GEMINI_API_KEY") and not merged.get("gemini_api_key"):
            merged["gemini_api_key"] = os.environ["GEMINI_API_KEY"]
        return merged


def save_settings(patch: dict) -> dict:
    current = load_settings()
    for k, v in patch.items():
        if k in DEFAULT_SETTINGS:
            current[k] = v
    with _lock:
        SETTINGS_PATH.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
    return current


def public_settings() -> dict:
    s = load_settings()
    key = s.get("gemini_api_key") or ""
    s["gemini_api_key"] = ""
    s["gemini_api_key_set"] = bool(key)
    s["gemini_backup_keys"] = [f"…{k[-4:]}" for k in s.get("gemini_backup_keys") or []]
    return s
