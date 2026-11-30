"""Turn candidate moments into sharp, de-duplicated, full-resolution keyframes on disk."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from . import media

MAX_KEYFRAMES = 120
SECONDS_PER_KEYFRAME = 6.0  # budget: ~1 keyframe per 6 s of video (free-tier quota is small)


def frame_name(t: float) -> str:
    ms = int(round(t * 1000))
    return f"t_{ms // 1000:06d}_{ms % 1000:03d}.jpg"


def _dhash(img: np.ndarray) -> int:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    s = cv2.resize(g, (17, 16), interpolation=cv2.INTER_AREA)
    bits = (s[:, 1:] > s[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def _colour_sig(img: np.ndarray) -> np.ndarray:
    return cv2.resize(img, (16, 9), interpolation=cv2.INTER_AREA).astype(np.float32)


def _ham(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def _prune(cands: list[dict], duration: float = 0.0) -> list[dict]:
    limit = MAX_KEYFRAMES
    if duration:
        limit = min(limit, max(12, int(duration / SECONDS_PER_KEYFRAME)))
    if len(cands) <= limit:
        return cands
    rank = {"blink": 5, "scene": 4, "local": 4, "speech": 3, "start": 2, "fallback": 0}
    scored = sorted(cands, key=lambda c: -max(rank.get(s, 1) for s in c["sources"]))
    keep = {id(c) for c in scored[:limit]}
    return [c for c in cands if id(c) in keep]


def _best_time(t0: float, offsets: list[float], sharp: list[list[float]], duration: float) -> tuple[float, float]:
    """Pick the offset whose nearest 4-fps sample is sharpest (sharpness measured during the candidate scan)."""
    if not sharp:
        return t0, -1.0
    ts = np.array([x[0] for x in sharp])
    ss = np.array([x[1] for x in sharp])
    best = (t0, -1.0)
    for off in offsets:
        t = min(max(t0 + off, 0.0), max(duration - 0.05, 0.0))
        i = int(np.abs(ts - t).argmin())
        if ss[i] > best[1]:
            best = (t, float(ss[i]))
    return best


def build_keyframes(src: Path, meta: dict, cand: dict, out_dir: Path,
                    progress: Callable[[float, str], None]) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    thumbs = out_dir / "thumbs"
    thumbs.mkdir(exist_ok=True)
    cands = _prune(cand["candidates"], meta.get("duration") or 0.0)
    sharp = cand.get("sharpness") or []
    kept: list[dict] = []
    last_sig = None
    n = len(cands)
    for i, c in enumerate(cands):
        t0 = c["t"]
        srcs = set(c["sources"])
        precise = bool({"local", "blink"} & srcs)
        # A detected change (scene cut, LED, digits) is only visible from t onwards: search forward,
        # otherwise we would pick the sharp frame *before* the change. Speech/fallback: search both ways.
        if {"local", "scene"} & srcs:
            offsets = [0.0, 0.1, 0.25] if precise else [0.0, 0.25, 0.5]
        elif "blink" in srcs:
            offsets = [-0.15, 0.0, 0.15]
        else:
            offsets = [-0.5, -0.25, 0.0, 0.25, 0.5]
        best_t, best_s = _best_time(t0, offsets, sharp, meta["duration"])
        name = frame_name(best_t)
        tpath = thumbs / name
        if not tpath.exists():
            media.extract_frame(src, best_t, tpath, max_width=480, quality=5)
        thumb = media.imread(tpath)
        if thumb is not None:
            sig = (_dhash(thumb), _colour_sig(thumb))
            # duplicate only if structure AND colour are unchanged (an LED turning red->green keeps the dHash)
            dup = last_sig is not None and _ham(sig[0], last_sig[0]) <= 4 and \
                float(np.abs(sig[1] - last_sig[1]).max()) < 30
            if dup and not precise and kept:
                kept[-1]["merged_times"].append(round(best_t, 2))
                kept[-1]["reasons"] = sorted(set(kept[-1]["reasons"]) | set(c["reasons"]))[:8]
                if tpath.name != kept[-1]["file"]:
                    tpath.unlink(missing_ok=True)
                continue
            last_sig = sig
        path = out_dir / name
        if not path.exists():
            media.extract_frame(src, best_t, path)  # native resolution
        item = {
            "id": name, "t": round(best_t, 2), "file": name, "sources": c["sources"],
            "reasons": c["reasons"], "blink": c.get("blink", False), "sharpness": round(best_s, 1),
            "merged_times": [], "burst": [],
        }
        if item["blink"]:
            for k, off in enumerate((-0.33, 0.33)):
                bt = min(max(best_t + off, 0), max(meta["duration"] - 0.05, 0))
                bname = name.replace(".jpg", f"_b{k}.jpg")
                if not (out_dir / bname).exists():
                    media.extract_frame(src, bt, out_dir / bname, max_width=1280, quality=3)
                item["burst"].append(bname)
        kept.append(item)
        progress((i + 1) / max(n, 1), f"Trích khung hình độ phân giải gốc: {i + 1}/{n}")
    return kept
