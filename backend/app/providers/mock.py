"""Offline provider: no AI, builds a rough SOP straight from transcript + detected changes.
Useful to try the UI/export without an API key, and for automated tests."""
from __future__ import annotations

import json
import re

from .base import Part


def _input(parts: list[Part]) -> dict:
    for p in parts:
        if isinstance(p, str) and p.startswith("INPUT_JSON:"):
            return json.loads(p[len("INPUT_JSON:"):])
    return {}


class MockProvider:
    name = "mock"

    def __init__(self, settings: dict | None = None):
        self.calls: list[str] = []

    def generate_json(self, *, task, system, parts, model=None, log=None):
        self.calls.append(task)
        data = _input(parts)
        if task == "observe":
            obs = []
            for k in data.get("keyframes", []):
                speech = re.sub(r"\[[\d.\-]+\]\s*", "", k.get("speech_around", "")).strip()
                words = re.findall(r"[A-Z][A-Za-z0-9]+(?:\s[A-Z][A-Za-z0-9]+)?", speech)
                obs.append({
                    "id": k["id"], "t": k["t"], "speech": speech[:300], "screen_text": [],
                    "parameters": [], "indicators": [{"name": "region", "color": "?", "state": "blinking"}]
                    if k.get("blinking_region_detected") else [],
                    "action": "", "merged_note": speech[:160], "is_step": bool(speech),
                    "needs_zoom": False, "unclear_terms": words[:2], "confidence": 0.3,
                })
            return {"observations": obs}
        if task == "zoom":
            return {"reads": []}
        if task == "terms":
            return {"terms": [{"term": t["term"], "category": "process", "vi": t["term"],
                               "explain_en": "(offline mode - no lookup)", "explain_vi": "(chế độ offline - chưa tra cứu)",
                               "sources": t.get("search_results", [])[:1], "confidence": 0.1}
                              for t in data.get("terms", [])]}
        if task == "synthesis":
            steps = []
            for o in data.get("observations", []):
                if not o.get("is_step"):
                    continue
                txt = o.get("merged_note") or o.get("speech") or ""
                if steps and steps[-1]["action"]["en"] == txt:
                    continue
                steps.append({"t_start": o["t"], "keyframes": [o["id"]], "action": {"en": txt, "vi": "[cần dịch] " + txt},
                              "checks": {"indicators": o.get("indicators", [])},
                              "evidence": {"speech": o.get("speech", "")}, "confidence": 0.2})
            name = data.get("video", {}).get("file", "")
            return {
                "general": {"equipment": {"en": name, "vi": name},
                            "summary": {"en": "Offline draft generated without AI.",
                                        "vi": "Bản nháp offline, chưa dùng AI. Hãy nhập Gemini API key để phân tích thật."}},
                "sections": [{"kind": "operation", "title": {"en": "Operation", "vi": "Vận hành"}, "steps": steps}],
                "open_questions": [{"en": "Generated in offline mode", "vi": "Tạo ở chế độ offline"}],
            }
        return {}
