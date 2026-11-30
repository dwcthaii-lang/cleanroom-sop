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
    secs = raw.get("sections") or []
    for sec in (secs if isinstance(secs, list) else [secs]):
        if not isinstance(sec, dict):
            continue
        steps = sec.get("steps") or []
        for st in (steps if isinstance(steps, list) else [steps]):
            if not isinstance(st, dict):
                continue
            kf = st.get("keyframes") or []
            ids = [i for i in ([kf] if isinstance(kf, str) else kf) if isinstance(i, str) and i in valid_ids]
            if not ids and times:  # fall back to the keyframe nearest to the step start
                t = schema._to_num(st.get("t_start")) or 0.0
                ids = [min(times, key=lambda x: abs(x[0] - t))[1]]
            st["keyframes"] = ids[:3]
    raw["glossary"] = glossary
    raw["video"] = {"id": video["id"], "file": video["name"], "duration_s": video.get("duration") or 0,
                    "language": transcript.get("language", "")}
    raw["generated_by"] = f"{provider.name} / prompts {prompts.SYNTH_VERSION}"
    raw["generated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    sop = schema.normalize(raw)
    _fill_missing_language(provider, sop, log)
    return sop


def _bi_fields(node, out: list):
    """Every {en, vi} pair in the SOP (glossary excluded: it has its own fields)."""
    if isinstance(node, dict):
        if "en" in node and "vi" in node and isinstance(node["en"], str) and isinstance(node["vi"], str):
            out.append(node)
        for k, v in node.items():
            if k != "glossary":
                _bi_fields(v, out)
    elif isinstance(node, list):
        for v in node:
            _bi_fields(v, out)
    return out


def _fill_missing_language(provider, sop: dict, log: Callable[[str], None]) -> None:
    """Some models (esp. the light fallback) answer with plain strings instead of {en, vi}.
    One extra request translates the missing side; if it fails the SOP is kept as is."""
    todo = [b for b in _bi_fields(sop, []) if bool(b["en"].strip()) != bool(b["vi"].strip())]
    if not todo:
        return
    log(f"Bổ sung bản dịch còn thiếu cho {len(todo)} mục...")
    items = [{"i": n, "text": b["en"] or b["vi"], "to": "vi" if b["en"] else "en"} for n, b in enumerate(todo)]
    try:
        for start in range(0, len(items), 120):
            chunk = items[start:start + 120]
            res = provider.generate_json(task="synthesis", system=prompts.TRANSLATE_SYSTEM,
                                         parts=[prompts.input_block({"items": chunk})], log=log)
            rows = res.get("items", res) if isinstance(res, dict) else res
            for r in rows or []:
                if not isinstance(r, dict):
                    continue
                try:
                    n = int(r.get("i"))
                except (TypeError, ValueError):
                    continue
                txt = str(r.get("text") or r.get("translation") or "").strip()
                if 0 <= n < len(todo) and txt:
                    b = todo[n]
                    b["vi" if b["en"] else "en"] = txt
    except Exception as e:  # noqa: BLE001  translation is a nice-to-have
        log(f"Không bổ sung được bản dịch ({str(e)[:200]}). Bạn có thể sửa trực tiếp trong bảng.")
