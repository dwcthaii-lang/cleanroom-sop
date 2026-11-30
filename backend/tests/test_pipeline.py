"""End-to-end test with the offline mock provider (no network, no API key)."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="sop_test_"))
os.environ["SOP_DATA_DIR"] = str(TMP / "data")

SRT = """1
00:00:01,000 --> 00:00:03,500
This tutorial shows the load lock pump down.

2
00:00:04,000 --> 00:00:06,000
Now press the PUMP button.

3
00:00:10,000 --> 00:00:12,000
Wait until the pressure reads 5.2E-3 Torr and the green light is on.

4
00:00:25,000 --> 00:00:27,000
If the yellow light is blinking, do not open the VENT valve.
"""


@pytest.fixture(scope="module")
def client():
    video = TMP / "sample_panel.mp4"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_video.py"), str(video)], check=True)
    video.with_suffix(".srt").write_text(SRT, encoding="utf-8")
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        c.put("/api/settings", json={"provider": "mock", "web_search": False})
        r = c.post("/api/videos/add", json={"path": str(video)})
        assert r.status_code == 200, r.text
        c.vid = r.json()["added"][0]["id"]
        yield c


def _wait(c, vid, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = c.get(f"/api/videos/{vid}").json()
        if v["status"] in ("done", "error"):
            return v
        time.sleep(0.5)
    raise AssertionError("timeout")


def test_full_pipeline(client):
    c, vid = client, client.vid
    assert c.post(f"/api/videos/{vid}/process", json={}).status_code == 200
    v = _wait(c, vid)
    assert v["status"] == "done", v["error"] + "\n" + "\n".join(v["log"])
    assert all(s == "done" for s in v["stages"].values())

    tr = c.get(f"/api/videos/{vid}/transcript").json()
    assert len(tr["segments"]) == 4 and tr["model"].startswith("subtitle:")

    kfs = c.get(f"/api/videos/{vid}/keyframes").json()
    times = [k["t"] for k in kfs]
    # value change at 10 s, LED at 12 s, value at 20 s, blinking ~25-32 s, scene cut at 34 s
    for target in (10, 12, 20, 34):
        assert any(abs(t - target) < 0.8 for t in times), (target, times)
    assert any(k["blink"] for k in kfs)
    img = c.get(f"/api/videos/{vid}/frames/{kfs[0]['file']}")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"

    sop = c.get(f"/api/videos/{vid}/sop").json()
    assert sop["sop"]["sections"][0]["steps"], sop
    assert sop["edited"] is False


def test_edit_and_export(client):
    c, vid = client, client.vid
    sop = c.get(f"/api/videos/{vid}/sop").json()["sop"]
    sop["sections"][0]["steps"][0]["action"]["vi"] = "Bấm nút PUMP (đã hiệu đính)"
    r = c.put(f"/api/videos/{vid}/sop", json=sop)
    assert r.status_code == 200
    got = c.get(f"/api/videos/{vid}/sop").json()
    assert got["edited"] and got["sop"]["sections"][0]["steps"][0]["action"]["vi"].endswith("(đã hiệu đính)")

    html = c.get(f"/api/videos/{vid}/export?fmt=html")
    assert html.status_code == 200 and "data:image/jpeg;base64," in html.text and "đã hiệu đính" in html.text
    full = c.get(f"/api/videos/{vid}/export?fmt=full")
    assert full.status_code == 200 and "_SOP.md" in full.headers["content-disposition"]
    t = full.text
    assert "đã hiệu đính" in t and "![Bước 1" in t and "(data:image/jpeg;base64," in t
    import re as _re
    assert _re.search(r"### Bước 1 · \[\d\d:\d\d", t)  # every step carries its timestamp
    assert "Phụ lục A" in t and "Phụ lục B" in t and _re.search(r"\*\*\[\d\d:\d\d – \d\d:\d\d\]\*\*", t)
    md = c.get(f"/api/videos/{vid}/export?fmt=md")
    assert md.headers["content-type"] == "application/zip"
    import io, zipfile
    z = zipfile.ZipFile(io.BytesIO(md.content))
    names = z.namelist()
    assert "sop.md" in names and any(n.startswith("images/") for n in names)
    text = z.read("sop.md").decode()
    for n in names:
        if n.startswith("images/"):
            assert n in text

    # cache: re-processing does no work
    c.post(f"/api/videos/{vid}/process", json={})
    v = _wait(c, vid)
    assert v["status"] == "done"
    assert not any("▶" in l for l in v["log"][-3:])

    # revert edits
    r = c.delete(f"/api/videos/{vid}/sop/edits").json()
    assert r["edited"] is False


def test_speech_anchor_unit():
    from app.pipeline.candidates import speech_anchors
    tr = {"segments": [{"start": 1, "end": 3, "text": "Bấm nút VENT và chờ 30 giây", "words": []},
                       {"start": 4, "end": 5, "text": "hello everyone", "words": []}]}
    a = speech_anchors(tr)
    assert a and all(x["t"] < 4 for x in a)


def test_subtitle_parse(tmp_path):
    from app.pipeline.stt import parse_subtitle
    p = tmp_path / "x.vtt"
    p.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<c>Hello</c>\n\n00:00:02.000 --> 00:00:03.000\nHello\n", encoding="utf-8")
    tr = parse_subtitle(p)
    assert len(tr["segments"]) == 1 and tr["segments"][0]["end"] == 3.0


def test_unicode_path_and_mkv_proxy(client):
    """Vietnamese folder/file names + .mkv (needs a browser-playable proxy)."""
    c = client
    d = TMP / "Thư mục video"
    d.mkdir(exist_ok=True)
    mkv = d / "Hướng dẫn máy PECVD.mkv"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(TMP / "sample_panel.mp4"), "-t", "15",
                    "-c:v", "libx265", "-preset", "ultrafast", "-c:a", "copy", str(mkv)], check=True)
    mkv.with_suffix(".srt").write_text(SRT, encoding="utf-8")  # STT model download is not possible in CI
    r = c.post("/api/videos/add", json={"path": str(d)})
    assert r.status_code == 200 and len(r.json()["added"]) == 1, r.text
    vid = r.json()["added"][0]["id"]
    c.post(f"/api/videos/{vid}/process", json={})
    v = _wait(c, vid)
    assert v["status"] == "done", v["error"] + "\n".join(v["log"])
    from app.config import CACHE_DIR
    assert (CACHE_DIR / vid / "proxy.mp4").exists()
    kfs = c.get(f"/api/videos/{vid}/keyframes").json()
    assert kfs and any(abs(k["t"] - 10) < 0.8 for k in kfs)
    s = c.get(f"/api/videos/{vid}/stream", headers={"Range": "bytes=0-99"})
    assert s.status_code == 206 and len(s.content) == 100
    h = c.get(f"/api/videos/{vid}/export?fmt=html")
    assert h.status_code == 200


def test_load_wav_without_pyav(tmp_path):
    """STT input is decoded with the stdlib, not PyAV (PyAV API drift broke faster-whisper on Windows)."""
    from app.pipeline import media
    from app.pipeline.stt import load_wav
    wav = tmp_path / "a.wav"
    media.extract_audio(TMP / "sample_panel.mp4", wav)
    a = load_wav(wav)
    assert a.dtype.name == "float32" and 39 * 16000 < len(a) < 41 * 16000 and abs(a).max() <= 1.0


def test_backup_keys_settings(client):
    c = client
    r = c.put("/api/settings", json={"add_backup_key": "AIzaBACKUP1234"}).json()
    assert r["gemini_backup_keys"] == ["…1234"]
    from app.config import load_settings
    assert load_settings()["gemini_backup_keys"] == ["AIzaBACKUP1234"]
    # saving the form again (masked list) must not overwrite stored keys
    c.put("/api/settings", json={**r, "provider": "mock"})
    assert load_settings()["gemini_backup_keys"] == ["AIzaBACKUP1234"]
    r = c.put("/api/settings", json={"remove_backup_key": 0}).json()
    assert r["gemini_backup_keys"] == []


def test_schema_accepts_sloppy_model_output():
    from app.schema import normalize
    raw = {"general": {"model": {"en": "JSR Nano Litho", "vi": "JSR Nano Litho"}, "purpose": "To align the mask", "summary": "Quy trình căn chỉnh",
                       "safety": {"ppe": ["Gloves"], "prerequisites": "Check power",
                                  "mandatory_warnings": ["Beware of red gauges"]}},
           "sections": [{"title": "Align", "steps": [
               {"action": "Press LOAD", "notes": {"warning": {"en": "Announce", "vi": ""}},
                "checks": {"screen_text": [{"en": "READY"}], "parameters": {"name": "vac", "value": 5}}},
               {"action": {"en": "x", "vi": "y"}, "notes": {"warning": {"en": "", "vi": ""}}, "keyframes": "k1",
                "t_start": "12.5s", "confidence": "high", "checks": "READY lit", "evidence": "heard"}]}, "stray"],
           "open_questions": "what?"}
    o = normalize(raw)
    g = o["general"]
    assert g["model"] == "JSR Nano Litho"
    assert g["purpose"] == {"en": "To align the mask", "vi": ""}
    assert g["summary"]["vi"] == "Quy trình căn chỉnh"
    assert g["safety"]["prerequisites"][0]["en"] == "Check power"
    assert g["safety"]["mandatory_warnings"][0]["en"] == "Beware of red gauges"
    s0, s1 = o["sections"][0]["steps"]
    assert s0["notes"] == [{"type": "warning", "en": "Announce", "vi": ""}]
    assert s0["checks"]["screen_text"] == ["READY"] and s0["checks"]["parameters"][0]["value"] == "5"
    assert s1["notes"] == [] and s1["keyframes"] == ["k1"]
    assert s1["t_start"] == 12.5 and s1["confidence"] == 0.0
    assert s1["checks"]["screen_text"] == ["READY lit"] and s1["evidence"]["action"] == "heard"
    assert o["open_questions"] == [{"en": "what?", "vi": ""}]


def test_missing_language_is_filled():
    from app.pipeline import synthesize

    class P:
        name = "fake"

        def generate_json(self, *, task, system, parts, log=None, model=None):
            if "translate" in system:
                return {"items": [{"i": 0, "text": "Nhấn LOAD"}]}
            return {"general": {}, "sections": [{"steps": [{"action": "Press LOAD", "t_start": 1}]}]}

    sop = synthesize.synthesize(P(), {"id": "v", "name": "a.mp4"}, {"segments": []}, [], [],
                                [{"id": "k1", "t": 1.0}], lambda m: None)
    assert sop["sections"][0]["steps"][0]["action"] == {"en": "Press LOAD", "vi": "Nhấn LOAD"}
