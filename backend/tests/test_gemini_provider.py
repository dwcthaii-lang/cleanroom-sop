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
    p._clients = {0: pytypes.SimpleNamespace(models=FakeModels(script))}
    p.client = p._clients[0]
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


def test_backup_key_rotation(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    p = GeminiProvider({"gemini_api_key": "k1", "gemini_backup_keys": ["k2"], "analysis_model": "main",
                        "synthesis_model": "main", "fallback_model": "lite", "requests_per_minute": 6000})
    day = "GenerateRequestsPerDayPerProjectPerModel exceeded"
    p._clients = {0: pytypes.SimpleNamespace(models=FakeModels([_err(429, day), _err(429, day)])),
                  1: pytypes.SimpleNamespace(models=FakeModels(['{"ok": 3}', '{"ok": 4}']))}
    logs = []
    assert p.generate_json(task="observe", system="s", parts=["a"], log=logs.append) == {"ok": 3}
    assert any("key #2" in l.lower() for l in logs)
    # sticky: next call goes straight to key 2
    assert p.generate_json(task="observe", system="s", parts=["a"]) == {"ok": 4}


def test_all_keys_exhausted_message(monkeypatch):
    import pytest
    from app.providers.base import ProviderError
    monkeypatch.setattr("time.sleep", lambda s: None)
    p = GeminiProvider({"gemini_api_key": "k1", "analysis_model": "main", "synthesis_model": "main",
                        "fallback_model": "lite", "requests_per_minute": 6000})
    day = "PerDay quota exceeded"
    p._clients = {0: pytypes.SimpleNamespace(models=FakeModels([_err(429, day), _err(429, day)]))}
    with pytest.raises(ProviderError, match="hết quota"):
        p.generate_json(task="observe", system="s", parts=["a"])


def test_timeout_is_retried(monkeypatch):
    p = make([TimeoutError("read timed out"), '{"ok": 5}'], monkeypatch)
    assert p.generate_json(task="observe", system="s", parts=["a"]) == {"ok": 5}


def test_overload_switches_model_then_splits_batch(monkeypatch, tmp_path):
    import cv2
    import numpy as np
    from app.pipeline import analyze

    monkeypatch.setattr("time.sleep", lambda s: None)
    busy = lambda: errors.ServerError(503, {"error": {"code": 503, "message": "overloaded", "status": "UNAVAILABLE"}})  # noqa: E731
    # 4-frame batch: main busy x2, lite busy x2 -> split; each 2-frame half succeeds
    p = make([busy(), busy(), busy(), busy(),
              '{"observations": [{"id": "a", "action": "A"}, {"id": "b", "action": "B"}]}',
              '{"observations": [{"action": "C"}, {"action": "D"}]}'], monkeypatch)
    for n in "abcd":
        cv2.imwrite(str(tmp_path / f"{n}.jpg"), np.zeros((20, 20, 3), np.uint8))
    kfs = [{"id": n, "t": i, "file": f"{n}.jpg", "reasons": [], "blink": False} for i, n in enumerate("abcd")]
    logs = []
    obs = analyze.analyze(p, kfs, tmp_path, {"segments": []}, {"frames_per_call": 4, "zoom_pass": False},
                          lambda *_: None, logs.append)
    assert [o["action"] for o in obs] == ["A", "B", "C", "D"]
    assert p.client.models.calls == ["main", "main", "lite", "lite", "main", "main"]
    assert any("chia lô" in l for l in logs)


def test_remembers_overloaded_and_spent_models(monkeypatch):
    busy = lambda: errors.ServerError(503, {"error": {"code": 503, "message": "overloaded", "status": "UNAVAILABLE"}})  # noqa: E731
    p = make([busy(), busy(), '{"ok": 1}', '{"ok": 2}',
              _err(429, "GenerateRequestsPerDayPerProjectPerModel exceeded"), '{"ok": 3}', '{"ok": 4}'], monkeypatch)
    assert p.generate_json(task="observe", system="s", parts=["a"]) == {"ok": 1}
    # main was overloaded a moment ago -> the next call goes straight to the fallback model
    assert p.generate_json(task="observe", system="s", parts=["a"]) == {"ok": 2}
    assert p.client.models.calls == ["main", "main", "lite", "lite"]
    p.cool.clear()
    assert p.generate_json(task="observe", system="s", parts=["a"]) == {"ok": 3}
    # main's daily quota is gone on this key -> not asked again
    assert p.generate_json(task="observe", system="s", parts=["a"]) == {"ok": 4}
    assert p.client.models.calls[4:] == ["main", "lite", "lite"]
