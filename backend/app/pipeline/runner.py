"""Job runner: stages with content-keyed cache, one background worker, resumable."""
from __future__ import annotations

import hashlib
import json
import queue
import threading
import time
import traceback
from collections import deque
from pathlib import Path

from .. import db
from ..config import CACHE_DIR, load_settings
from ..providers import get_provider
from . import analyze, candidates, keyframes, media, prompts, stt, synthesize, terms

STAGES = ["ingest", "audio", "stt", "candidates", "keyframes", "analyze", "terms", "synthesis"]
STAGE_LABEL = {
    "ingest": "Đọc thông tin video", "audio": "Tách âm thanh", "stt": "Nhận dạng giọng nói",
    "candidates": "Tìm mốc thay đổi", "keyframes": "Trích khung hình", "analyze": "Phân tích 3 nguồn",
    "terms": "Tra cứu thuật ngữ", "synthesis": "Tổng hợp SOP",
}
WEIGHT = {"ingest": 2, "audio": 3, "stt": 25, "candidates": 12, "keyframes": 8, "analyze": 35, "terms": 7, "synthesis": 8}
CODE_VERSION = {"candidates": "4", "keyframes": "4"}

_logs: dict[str, deque] = {}
_q: "queue.Queue[tuple[str, str | None]]" = queue.Queue()
_cancel: set[str] = set()


class Cancelled(Exception):
    pass


def vdir(vid: str) -> Path:
    d = CACHE_DIR / vid
    d.mkdir(parents=True, exist_ok=True)
    return d


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path: Path, obj) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def log(vid: str, msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    _logs.setdefault(vid, deque(maxlen=300)).append(line)
    try:
        with (vdir(vid) / "log.txt").open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def get_log(vid: str) -> list[str]:
    if vid not in _logs:
        p = CACHE_DIR / vid / "log.txt"
        if p.exists():
            _logs[vid] = deque(p.read_text(encoding="utf-8", errors="replace").splitlines()[-300:], maxlen=300)
    return list(_logs.get(vid, []))


def _h(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def stage_keys(vid: str, s: dict) -> dict:
    k = {}
    k["ingest"] = _h(vid)
    k["audio"] = _h(k["ingest"])
    k["stt"] = _h(k["audio"], s["stt_model"], s["stt_language"])
    k["candidates"] = _h(k["stt"], s["scene_threshold"], s["local_change_threshold"], s["max_gap_s"], CODE_VERSION["candidates"])
    k["keyframes"] = _h(k["candidates"], CODE_VERSION["keyframes"])
    k["analyze"] = _h(k["keyframes"], s["provider"], s["analysis_model"], s["zoom_pass"], prompts.PROMPT_VERSION)
    k["terms"] = _h(k["analyze"], s["web_search"], s["max_terms"])
    k["synthesis"] = _h(k["terms"], s["synthesis_model"], prompts.PROMPT_VERSION)
    return k


def stage_status(vid: str) -> dict:
    man = read_json(vdir(vid) / "manifest.json", {})
    keys = stage_keys(vid, load_settings())
    return {st: ("done" if man.get(st) == keys[st] else ("stale" if st in man else "todo")) for st in STAGES}


def enqueue(vid: str, from_stage: str | None = None) -> None:
    db.update_video(vid, status="queued", message="Đang chờ trong hàng đợi", error="")
    _cancel.discard(vid)
    _q.put((vid, from_stage))


def cancel(vid: str) -> None:
    _cancel.add(vid)


def source_for_frames(vid: str, video: dict) -> Path:
    """OpenCV/ffmpeg read the original file (full resolution); proxy only if original is unreadable."""
    return Path(video["path"])


def playable_path(vid: str, video: dict) -> Path:
    p = vdir(vid) / "proxy.mp4"
    return p if p.exists() else Path(video["path"])


def process(vid: str, from_stage: str | None = None) -> None:
    video = db.get_video(vid)
    if not video:
        return
    s = load_settings()
    d = vdir(vid)
    keys = stage_keys(vid, s)
    man = read_json(d / "manifest.json", {})
    if from_stage in STAGES:
        for st in STAGES[STAGES.index(from_stage):]:
            man.pop(st, None)
    src = Path(video["path"])
    if not src.exists():
        raise FileNotFoundError(f"Không tìm thấy file video: {src}")
    provider = None
    total_w = sum(WEIGHT.values())

    def mark(st):
        man[st] = keys[st]
        write_json(d / "manifest.json", man)

    for st in STAGES:
        if vid in _cancel:
            raise Cancelled()
        base = sum(WEIGHT[x] for x in STAGES[:STAGES.index(st)]) / total_w

        def prog(p, msg, _st=st, _base=base):
            if vid in _cancel:
                raise Cancelled()
            db.update_video(vid, stage=_st, progress=round(_base + WEIGHT[_st] / total_w * max(0.0, min(p, 1.0)), 4),
                            message=msg)

        if man.get(st) == keys[st]:
            continue
        log(vid, f"▶ {STAGE_LABEL[st]}")
        prog(0, STAGE_LABEL[st] + "...")
        t0 = time.time()
        if st == "ingest":
            meta = media.probe(src)
            if media.needs_proxy(src, meta):
                log(vid, "Định dạng trình duyệt không phát trực tiếp được, tạo bản proxy H.264...")
                prog(0.2, "Tạo bản proxy H.264 để phát trên trình duyệt...")
                media.make_proxy(src, d / "proxy.mp4")
            write_json(d / "meta.json", meta)
            db.update_video(vid, duration=meta["duration"])
        elif st == "audio":
            meta = read_json(d / "meta.json")
            if meta.get("has_audio"):
                media.extract_audio(src, d / "audio.wav")
        elif st == "stt":
            meta = read_json(d / "meta.json")
            sub = stt.find_subtitle(src)
            if sub:
                tr = stt.parse_subtitle(sub)
                log(vid, f"Dùng phụ đề có sẵn thay cho nhận dạng giọng nói: {sub.name}")
            elif meta.get("has_audio") and (d / "audio.wav").exists():
                tr = stt.transcribe(d / "audio.wav", s["stt_model"], s["stt_language"], meta["duration"], prog)
            else:
                tr = {"language": "", "segments": []}
                log(vid, "Video không có âm thanh, bỏ qua nhận dạng giọng nói.")
            write_json(d / "transcript.json", tr)
            log(vid, f"Ngôn ngữ: {tr.get('language')} · {len(tr['segments'])} đoạn lời nói")
        elif st == "candidates":
            c = candidates.find_candidates(src, read_json(d / "meta.json"), read_json(d / "transcript.json"), s, prog)
            write_json(d / "candidates.json", c)
            log(vid, f"Mốc: scene={c['counts']['scene']}, cục bộ={c['counts']['local']}, lời nói={c['counts']['speech']}, "
                     f"nhấp nháy={c['counts']['blink']} → {len(c['candidates'])} mốc sau khi gộp")
        elif st == "keyframes":
            kfs = keyframes.build_keyframes(src, read_json(d / "meta.json"), read_json(d / "candidates.json"),
                                            d / "keyframes", prog)
            write_json(d / "keyframes.json", kfs)
            log(vid, f"{len(kfs)} khung hình chính (đã loại trùng)")
        else:
            provider = provider or get_provider(s)
            kfs = read_json(d / "keyframes.json", [])
            tr = read_json(d / "transcript.json", {})

            def status(m, _st=st):
                # provider waits (429, timeouts) go to the log AND the progress line in the UI
                log(vid, m)
                db.update_video(vid, message=m)
            if st == "analyze":
                pkey_path = d / "observations.partial.json"
                part = read_json(pkey_path, {})
                partial = part.get("data", {}) if part.get("key") == keys["analyze"] else {}
                if partial:
                    log(vid, f"Tiếp tục từ lần chạy trước: {len(partial)} khung đã phân tích")
                obs = analyze.analyze(provider, kfs, d / "keyframes", tr, s, prog, status, partial,
                                      lambda data: write_json(pkey_path, {"key": keys["analyze"], "data": data}))
                write_json(d / "observations.json", obs)
            elif st == "terms":
                obs = read_json(d / "observations.json", [])
                hint = _equipment_hint(obs, video["name"])
                gl = terms.research(provider, obs, s, hint, prog, status)
                write_json(d / "glossary.json", gl)
                log(vid, f"{len(gl)} thuật ngữ trong bảng thuật ngữ")
            elif st == "synthesis":
                sop = synthesize.synthesize(provider, video, tr, read_json(d / "observations.json", []),
                                            read_json(d / "glossary.json", []), kfs, status)
                write_json(d / "sop.generated.json", sop)
                n = sum(len(x["steps"]) for x in sop["sections"])
                log(vid, f"SOP: {len(sop['sections'])} phần, {n} bước")
        mark(st)
        log(vid, f"✓ {STAGE_LABEL[st]} ({time.time() - t0:.1f}s)")


def _equipment_hint(obs: list[dict], filename: str) -> str:
    stem = Path(filename).stem.replace("_", " ").replace("-", " ")
    return stem[:60]


def _worker():
    while True:
        vid, from_stage = _q.get()
        try:
            db.update_video(vid, status="running", error="")
            process(vid, from_stage)
            db.update_video(vid, status="done", progress=1.0, stage="", message="Hoàn tất")
            log(vid, "Hoàn tất.")
        except Cancelled:
            db.update_video(vid, status="interrupted", message="Đã dừng. Bấm Xử lý để chạy tiếp từ cache.")
            log(vid, "Đã dừng theo yêu cầu.")
        except Exception as e:  # noqa: BLE001
            db.update_video(vid, status="error", error=str(e)[:2000], message="Lỗi")
            log(vid, "LỖI: " + str(e))
            log(vid, traceback.format_exc()[-1500:])
        finally:
            _cancel.discard(vid)
            _q.task_done()


_started = False


def start_worker():
    global _started
    if not _started:
        threading.Thread(target=_worker, daemon=True, name="sop-worker").start()
        _started = True
