"""Pick the moments worth a keyframe.

Four sources, because a global scene score alone misses what matters on a tool panel:
an LED changing colour or one number changing on a screen touches a tiny fraction of
the image and barely moves the global score.

1. global scene change (ffmpeg scene score)    -> camera cuts, hand entering, panel swap
2. local change on an 8x8 grid (OpenCV, 4 fps) -> LED on/off/colour, digits changing, blinking
3. speech anchors from the transcript          -> "press", "turn", numbers + units, warnings
4. fallback every `max_gap_s`                  -> nothing is left uncovered
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from . import media

ACTION_WORDS = [
    # English
    "press", "push", "click", "select", "turn", "rotate", "switch", "open", "close", "load", "unload",
    "insert", "remove", "place", "put", "set", "enter", "type", "start", "stop", "abort", "run",
    "vent", "pump", "purge", "evacuate", "wait", "check", "confirm", "verify", "make sure", "ensure",
    "lock", "unlock", "clamp", "release", "raise", "lower", "align", "adjust", "log in", "login",
    "warning", "caution", "danger", "never", "do not", "don't", "must", "important", "alarm", "error",
    "light", "led", "indicator", "green", "red", "yellow", "amber", "blinking", "flashing",
    # Vietnamese
    "bấm", "nhấn", "ấn", "chọn", "xoay", "vặn", "bật", "tắt", "mở", "đóng", "đặt", "lấy", "nạp",
    "chờ", "đợi", "kiểm tra", "xác nhận", "đảm bảo", "khóa", "mở khóa", "nhập", "chạy", "dừng",
    "cảnh báo", "chú ý", "lưu ý", "không được", "nguy hiểm", "đèn", "xanh", "đỏ", "vàng", "nhấp nháy",
]
MAD_THRESHOLD = 8.0
_UNIT_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:m?torr|pa|mbar|bar|psi|sccm|slm|w|kw|v|kv|ma|a|°c|c|degrees?|rpm|nm|um|µm|mm|"
    r"s|sec|seconds?|min|minutes?|%|percent|giây|phút|độ)\b",
    re.IGNORECASE,
)


def speech_anchors(transcript: dict) -> list[dict]:
    out = []
    for seg in transcript.get("segments", []):
        text = seg["text"].lower()
        hits = [w for w in ACTION_WORDS if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text)]
        has_num = bool(_UNIT_RE.search(text))
        if not hits and not has_num:
            continue
        # time of the first trigger word if we have word timestamps
        t = seg["start"]
        for w in seg.get("words", []):
            lw = w["w"].lower().strip(".,!?")
            if any(lw.startswith(h.split()[0]) for h in hits) or (has_num and any(ch.isdigit() for ch in lw)):
                t = w["s"]
                break
        reason = "speech:" + ",".join(hits[:3]) + (",number" if has_num else "")
        out.append({"t": t, "source": "speech", "reason": reason, "score": 1.0})
        # hands usually act a moment after the instruction
        out.append({"t": min(seg["end"], t + 1.5), "source": "speech", "reason": "after-speech", "score": 0.6})
    return out


def local_changes(src: Path, duration: float, threshold: float, progress: Callable[[float, str], None],
                  sample_fps: float = 4.0, grid: int = 8) -> tuple[list[dict], list[dict], list[list[float]]]:
    """Per-cell change detection. Returns (events, blink_windows, sharpness series [[t, s], ...])."""
    prev = None
    events: list[dict] = []
    series: list[tuple[float, np.ndarray]] = []  # (t, per-cell brightness) for blink detection
    sharp: list[list[float]] = []
    for t, frame in media.iter_frames(src, sample_fps, grid * 80, grid * 45):
        small = frame
        g0 = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        sharp.append([round(t, 3), round(float(cv2.Laplacian(g0, cv2.CV_64F).var()), 1)])
        gray = cv2.GaussianBlur(g0, (3, 3), 0).astype(np.float32)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).astype(np.float32)
        # per-cell mean of V (brightness) and a saturation-weighted hue vector (colour)
        cells = hsv.reshape(grid, 45, grid, 80, 3).transpose(0, 2, 1, 3, 4).reshape(grid, grid, -1, 3)
        v = cells[..., 2].mean(-1)
        sat = cells[..., 1] / 255.0
        ang = cells[..., 0] * (np.pi / 90.0)
        hx = (np.cos(ang) * sat).mean(-1) * 100
        hy = (np.sin(ang) * sat).mean(-1) * 100
        feat = np.stack([v, hx, hy], -1)
        series.append((t, v.copy()))
        if prev is not None:
            colour_d = np.abs(feat - prev[0]).max(-1)
            # text/digit changes: mean absolute pixel difference inside each cell
            mad = np.abs(gray - prev[1]).reshape(grid, 45, grid, 80).mean((1, 3))
            changed = (colour_d > threshold) | (mad > MAD_THRESHOLD)
            frac = changed.mean()
            # local: a few cells changed strongly while most of the frame is stable
            if changed.any() and frac < 0.35:
                ys, xs = np.nonzero(changed)
                score = float(max(colour_d.max() / 100.0, mad.max() / 50.0))
                events.append({
                    "t": t, "source": "local", "score": score,
                    "reason": f"local-change cells={len(ys)}",
                    "cells": [[int(y), int(x)] for y, x in zip(ys[:8], xs[:8])],
                })
        prev = (feat, gray)
        if duration and len(series) % 40 == 0:
            progress(min(t / duration, 1.0), f"Quét thay đổi cục bộ (đèn, chữ): {t:.0f}/{duration:.0f}s")
    blinks = _blinks(series, sample_fps)
    events = [e for e in events if not _inside_blink(e, blinks)]
    return _collapse(events, 0.75), blinks, sharp


def _inside_blink(e: dict, blinks: list[dict]) -> bool:
    """A blinking LED would otherwise produce a 'change' every half second."""
    cells = {tuple(c) for c in e.get("cells", [])}
    for b in blinks:
        if b["start"] - 0.1 <= e["t"] <= b["end"] + 0.1 and cells and cells <= {tuple(c) for c in b["cells"]}:
            return True
    return False


def _blinks(series: list[tuple[float, np.ndarray]], fps: float, win_s: float = 2.0) -> list[dict]:
    """A cell whose brightness flips up/down >= 3 times inside a 2 s window is 'blinking'."""
    if len(series) < 6:
        return []
    ts = np.array([s[0] for s in series])
    v = np.stack([s[1] for s in series])  # T x g x g
    # remove whole-frame brightness swings (camera auto-exposure, mains flicker under yellow
    # lithography light) so only a *local* on/off pattern counts as blinking
    v = v - v.mean(axis=(1, 2), keepdims=True)
    win = max(4, int(win_s * fps))
    out = []
    for i in range(0, len(ts) - win, max(1, win // 2)):
        seg = v[i:i + win]
        amp = seg.max(0) - seg.min(0)
        mean = seg.mean(0)
        sign = np.sign(seg - mean)
        flips = (np.diff(sign, axis=0) != 0).sum(0)
        mask = (amp > 20) & (flips >= 3)
        if mask.any() and mask.mean() < 0.1:
            ys, xs = np.nonzero(mask)
            out.append({"t": float(ts[i + win // 2]), "start": float(ts[i]), "end": float(ts[i + win - 1]),
                        "cells": [[int(y), int(x)] for y, x in zip(ys[:8], xs[:8])]})
    # merge overlapping windows
    merged: list[dict] = []
    for b in out:
        if merged and b["start"] <= merged[-1]["end"]:
            merged[-1]["end"] = b["end"]
        else:
            merged.append(dict(b))
    for m in merged:
        m["t"] = (m["start"] + m["end"]) / 2
    return merged


def _collapse(events: list[dict], gap: float) -> list[dict]:
    """Keep the strongest event in each burst so a hand moving across the panel isn't 40 events."""
    out: list[dict] = []
    for e in sorted(events, key=lambda e: e["t"]):
        if out and e["t"] - out[-1]["t"] < gap:
            if e["score"] > out[-1]["score"]:
                out[-1] = e
        else:
            out.append(e)
    return out


def merge(all_events: list[dict], duration: float, max_gap: float, min_sep: float = 1.0) -> list[dict]:
    pri = {"local": 3, "speech": 2, "scene": 2, "blink": 4, "fallback": 0, "start": 1}
    ev = sorted((e for e in all_events if 0 <= e["t"] <= max(duration - 0.05, 0)), key=lambda e: e["t"])
    groups: list[list[dict]] = []
    for e in ev:
        if groups and e["t"] - groups[-1][0]["t"] < min_sep:
            groups[-1].append(e)
        else:
            groups.append([e])
    merged = []
    for g in groups:
        best = max(g, key=lambda e: (pri.get(e["source"], 0), e.get("score", 0)))
        merged.append({
            "t": round(best["t"], 2),
            "sources": sorted({e["source"] for e in g}),
            "reasons": sorted({e.get("reason", e["source"]) for e in g})[:6],
            "blink": any(e["source"] == "blink" for e in g),
        })
    # fallback fill
    filled = []
    last = 0.0
    for m in merged + [{"t": duration, "end": True}]:
        while m["t"] - last > max_gap:
            last += max_gap
            if duration - last > 0.5:
                filled.append({"t": round(last, 2), "sources": ["fallback"], "reasons": ["max-gap"], "blink": False})
        if not m.get("end"):
            filled.append(m)
            last = m["t"]
    if not filled or filled[0]["t"] > 1.0:
        filled.insert(0, {"t": 0.5 if duration > 1 else 0.0, "sources": ["start"], "reasons": ["start"], "blink": False})
    return filled


def find_candidates(src: Path, meta: dict, transcript: dict, settings: dict,
                    progress: Callable[[float, str], None]) -> dict:
    dur = meta["duration"]
    progress(0.0, "Phát hiện chuyển cảnh (scene change)...")
    scenes = [{"t": t, "source": "scene", "score": s, "reason": f"scene={s:.2f}"}
              for t, s in media.scene_changes(src, float(settings["scene_threshold"]))]
    local, blinks, sharp = local_changes(src, dur, float(settings["local_change_threshold"]),
                                  lambda p, m: progress(0.1 + 0.85 * p, m))
    speech = speech_anchors(transcript)
    blink_ev = [{"t": b["t"], "source": "blink", "score": 1.0, "reason": "blinking"} for b in blinks]
    merged = merge(scenes + local + speech + blink_ev, dur, float(settings["max_gap_s"]))
    return {
        "counts": {"scene": len(scenes), "local": len(local), "speech": len(speech), "blink": len(blinks)},
        "blinks": blinks,
        "sharpness": sharp,
        "candidates": merged,
    }
