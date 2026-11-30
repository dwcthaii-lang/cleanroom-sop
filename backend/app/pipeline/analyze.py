"""Per-keyframe 3-source analysis (speech x screen/indicators x action) + targeted zoom pass."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

import cv2

from ..providers.base import Image, ProviderBusy
from . import media, prompts


def speech_window(transcript: dict, t: float, before: float = 8.0, after: float = 4.0) -> str:
    parts = []
    for s in transcript.get("segments", []):
        if s["end"] >= t - before and s["start"] <= t + after:
            parts.append(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}")
    return "\n".join(parts)


def _jpeg(path: Path, max_side: int = 2048, quality: int = 90) -> bytes:
    img = media.imread(path)
    if img is None:
        return path.read_bytes()
    h, w = img.shape[:2]
    s = max_side / max(h, w)
    if s < 1:
        img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes() if ok else path.read_bytes()


def _crop(path: Path, bbox: list[float], min_side: int = 1024) -> bytes | None:
    img = media.imread(path)
    if img is None or not bbox or len(bbox) != 4:
        return None
    h, w = img.shape[:2]
    x0, y0, x1, y1 = [max(0.0, min(1.0, float(v))) for v in bbox]
    if x1 <= x0 or y1 <= y0:
        return None
    padx, pady = (x1 - x0) * 0.1, (y1 - y0) * 0.1
    x0, y0, x1, y1 = max(0, x0 - padx), max(0, y0 - pady), min(1, x1 + padx), min(1, y1 + pady)
    crop = img[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
    if crop.size == 0:
        return None
    ch, cw = crop.shape[:2]
    if max(ch, cw) < min_side:  # upscale small panels so digits are legible
        s = min_side / max(ch, cw)
        crop = cv2.resize(crop, (int(cw * s), int(ch * s)), interpolation=cv2.INTER_CUBIC)
    ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return buf.tobytes() if ok else None


def _observe(provider, batch: list[dict], kf_dir: Path, transcript: dict, prev_summary: str,
             log: Callable[[str], None], depth: int = 0) -> list:
    """One observe request; when Gemini is overloaded (503/504) split the batch in half
    (smaller requests finish before the server deadline) and finally wait and retry."""
    items = [{"id": k["id"], "t": k["t"], "selected_because": k["reasons"],
              "blinking_region_detected": k["blink"], "speech_around": speech_window(transcript, k["t"])}
             for k in batch]
    parts: list = [prompts.input_block({"previous_context": prev_summary, "keyframes": items})]
    for k in batch:
        parts.append(Image(_jpeg(kf_dir / k["file"], 1600, 88), label=f"Keyframe id={k['id']} t={k['t']}s:"))
        for b in k.get("burst", []):
            parts.append(Image(_jpeg(kf_dir / b, 1024, 85), label=f"Burst frame (±0.33s) for {k['id']}:"))
    try:
        res = provider.generate_json(task="observe", system=prompts.OBSERVE_SYSTEM, parts=parts, log=log)
    except ProviderBusy:
        if len(batch) > 1:
            half = (len(batch) + 1) // 2
            log(f"Gemini quá tải: chia lô {len(batch)} khung thành 2 lô nhỏ hơn...")
            return (_observe(provider, batch[:half], kf_dir, transcript, prev_summary, log, depth)
                    + _observe(provider, batch[half:], kf_dir, transcript, prev_summary, log, depth))
        if depth >= 4:
            raise
        wait = 60 * (depth + 1)
        log(f"Gemini vẫn quá tải, chờ {wait}s rồi thử lại (lần {depth + 1}/4)...")
        time.sleep(wait)
        return _observe(provider, batch, kf_dir, transcript, prev_summary, log, depth + 1)
    out = res.get("observations", res) if isinstance(res, dict) else res
    if not isinstance(out, list):
        out = []
    result = []
    for i, o in enumerate(out):
        if not isinstance(o, dict):
            continue
        if not o.get("id") and i < len(batch):  # model dropped the id: use the position in this request
            o = dict(o, id=batch[i]["id"])
        result.append(o)
    return result


def analyze(provider, keyframes: list[dict], kf_dir: Path, transcript: dict, settings: dict,
            progress: Callable[[float, str], None], log: Callable[[str], None],
            partial: dict | None = None, save_partial: Callable[[dict], None] | None = None) -> list[dict]:
    """Batch keyframes into few requests (free tier = few requests per minute).
    `partial` lets an interrupted run resume without re-sending finished batches."""
    per_call = max(1, int(settings.get("frames_per_call") or 4))
    done: dict = dict(partial or {})
    batches = [keyframes[i:i + per_call] for i in range(0, len(keyframes), per_call)]
    prev_summary = ""
    for bi, batch in enumerate(batches):
        if all(k["id"] in done for k in batch):
            continue
        progress(bi / len(batches), f"Phân tích khung hình (3 nguồn): lô {bi + 1}/{len(batches)} – đang chờ Gemini trả lời...")
        log(f"Lô {bi + 1}/{len(batches)}: gửi {len(batch)} khung tới Gemini (mỗi lần gọi có thể mất 1–3 phút)...")
        t0 = time.time()
        obs_list = _observe(provider, batch, kf_dir, transcript, prev_summary, log)
        by_id = {o.get("id"): o for o in obs_list if isinstance(o, dict)}
        for idx, k in enumerate(batch):
            o = by_id.get(k["id"]) or (obs_list[idx] if idx < len(obs_list) and isinstance(obs_list[idx], dict) else {})
            o = dict(o)
            o["id"], o["t"] = k["id"], k["t"]
            done[k["id"]] = o
        last = done[batch[-1]["id"]]
        prev_summary = (last.get("merged_note") or last.get("action") or "")[:300]
        if save_partial:
            save_partial(done)
        log(f"Lô {bi + 1}/{len(batches)} xong sau {time.time() - t0:.0f}s – đã phân tích {len(done)}/{len(keyframes)} khung.")

    # Zoom pass: re-read small displays the model flagged as unreadable
    if settings.get("zoom_pass", True):
        need = [k for k in keyframes if done.get(k["id"], {}).get("needs_zoom") and not done[k["id"]].get("zoom")]
        for bi in range(0, len(need), per_call):
            batch = need[bi:bi + per_call]
            parts = [prompts.input_block({"crops": [k["id"] for k in batch]})]
            used = []
            for k in batch:
                data = _crop(kf_dir / k["file"], done[k["id"]].get("panel_bbox") or [])
                if data:
                    parts.append(Image(data, label=f"Crop id={k['id']}:"))
                    used.append(k)
            if not used:
                continue
            progress(1.0, f"Phóng to vùng màn hình/đèn khó đọc: {bi + len(used)}/{len(need)}")
            res = provider.generate_json(task="zoom", system=prompts.ZOOM_SYSTEM, parts=parts, log=log)
            reads = res.get("reads", []) if isinstance(res, dict) else res
            for r in reads:
                o = done.get(r.get("id"))
                if not o:
                    continue
                o["zoom"] = r
                o["screen_text"] = list(dict.fromkeys((o.get("screen_text") or []) + (r.get("screen_text") or [])))
                o["parameters"] = (o.get("parameters") or []) + (r.get("parameters") or [])
                o["indicators"] = (o.get("indicators") or []) + (r.get("indicators") or [])
            if save_partial:
                save_partial(done)
    return [done[k["id"]] for k in keyframes if k["id"] in done]
