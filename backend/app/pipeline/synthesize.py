"""Final SOP synthesis + post-processing (keyframe ids validated, steps numbered, schema enforced)."""
from __future__ import annotations

import datetime as dt
from typing import Callable

from .. import schema
from . import prompts


def _compact_obs(o: dict) -> dict:
    keep = ("id", "t", "speech", "screen_text", "parameters", "indicators", "action", "merged_note",
            "conflict", "is_step", "warning", "confidence")
    return {k: o[k] for k in keep if o.get(k) not in (None, "", [], {})}


def synthesize(provider, video: dict, transcript: dict, observations: list[dict], glossary: list[dict],
               keyframes: list[dict], log: Callable[[str], None]) -> dict:
    payload = {
        "video": {"file": video["name"], "duration_s": video.get("duration"), "language": transcript.get("language")},
        "transcript": [f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in transcript.get("segments", [])],
        "observations": [_compact_obs(o) for o in observations],
        "glossary": [{k: g.get(k) for k in ("term", "vi", "explain_en", "category")} for g in glossary],
        "keyframe_ids": [k["id"] for k in keyframes],
    }
    raw = provider.generate_json(task="synthesis", system=prompts.SYNTH_SYSTEM,
                                 parts=[prompts.input_block(payload)], log=log)
    if not isinstance(raw, dict):
        raw = {"sections": [{"kind": "operation", "steps": raw}]}
    valid_ids = {k["id"] for k in keyframes}
    times = sorted((k["t"], k["id"]) for k in keyframes)
    for sec in raw.get("sections", []) or []:
        for st in sec.get("steps", []) or []:
            ids = [i for i in (st.get("keyframes") or []) if i in valid_ids]
            if not ids and times:  # fall back to the keyframe nearest to the step start
                t = float(st.get("t_start") or 0)
                ids = [min(times, key=lambda x: abs(x[0] - t))[1]]
            st["keyframes"] = ids[:3]
    raw["glossary"] = glossary
    raw["video"] = {"id": video["id"], "file": video["name"], "duration_s": video.get("duration") or 0,
                    "language": transcript.get("language", "")}
    raw["generated_by"] = f"{provider.name} / prompts {prompts.PROMPT_VERSION}"
    raw["generated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    return schema.normalize(raw)
