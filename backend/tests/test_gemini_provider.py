"""Gemini provider: retry on per-minute 429, fall back on daily quota / unknown model. No network."""
import types as pytypes

from google.genai import errors

from app.providers.base import Image, parse_json
from app.providers.gemini import GeminiProvider, _retry_delay


def _err(code, msg):
    return errors.ClientError(code, {"error": {"code": code, "message": msg, "status": "X"}})


class FakeModels:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append(model)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return pytypes.SimpleNamespace(text=item)


def make(script, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    p = GeminiProvider({"gemini_api_key": "x", "analysis_model": "main", "synthesis_model": "main",
                        "fallback_model": "lite", "requests_per_minute": 6000})
    p.client = pytypes.SimpleNamespace(models=FakeModels(script))
    return p


def test_retry_then_ok(monkeypatch):
    p = make([_err(429, "Quota exceeded per minute. Please retry in 3s"), '```json\n{"ok": 1}\n```'], monkeypatch)
    assert p.generate_json(task="observe", system="s", parts=["a", Image(b"x")]) == {"ok": 1}
    assert p.client.models.calls == ["main", "main"]


def test_daily_quota_falls_back(monkeypatch):
    p = make([_err(429, "GenerateRequestsPerDayPerProjectPerModel exceeded"), '{"ok": 2}'], monkeypatch)
    assert p.generate_json(task="synthesis", system="s", parts=["a"]) == {"ok": 2}
    assert p.client.models.calls == ["main", "lite"]


def test_unknown_model_falls_back(monkeypatch):
    p = make([_err(404, "models/main is not found"), '[1,2]'], monkeypatch)
    assert p.generate_json(task="observe", system="s", parts=["a"]) == [1, 2]


def test_helpers():
    assert _retry_delay("Please retry in 12.5s") == 13.5
    assert parse_json('noise {"a": [1]} tail') == {"a": [1]}
