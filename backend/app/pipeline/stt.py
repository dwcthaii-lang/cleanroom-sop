"""Speech-to-text with faster-whisper on CPU (int8)."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable

_models: dict[str, object] = {}
PROMPTS = {
    "en": "Cleanroom equipment operation tutorial: vacuum, chamber, wafer, pump down, vent, recipe, "
          "interlock, N2 purge, mTorr, sccm, RF power, load lock.",
    "vi": "Hướng dẫn vận hành thiết bị phòng sạch: buồng chân không, wafer, bơm, xả khí, recipe, "
          "load lock, áp suất mTorr, lưu lượng sccm, công suất RF.",
}
_lock = threading.Lock()


def _model(name: str):
    from faster_whisper import WhisperModel  # heavy import, keep lazy

    with _lock:
        if name not in _models:
            # leave half the cores free so the web UI and video playback stay responsive
            threads = max(1, (os.cpu_count() or 4) // 2)
            _models[name] = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=threads)
        return _models[name]


def load_wav(path: Path):
    """Read our own 16 kHz mono PCM WAV (made by ffmpeg) into float32 numpy.
    Passing an array to faster-whisper avoids its PyAV decoder, whose API changes between
    PyAV releases (e.g. 'open() got an unexpected keyword argument metadata_errors')."""
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise ValueError("audio.wav phải là PCM 16-bit mono")
        rate = w.getframerate()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    if rate != 16000:
        raise ValueError(f"audio.wav có tần số {rate} Hz, cần 16000 Hz")
    return data.astype(np.float32) / 32768.0


def transcribe(audio: Path, model_name: str, language: str, duration: float,
               progress: Callable[[float, str], None]) -> dict:
    progress(0.0, f"Đang tải mô hình nhận dạng giọng nói '{model_name}' (lần đầu tải ~0.5 GB, có thể mất vài phút)...")
    model = _model(model_name)
    lang = None if language in ("", "auto", None) else language
    segments, info = model.transcribe(
        load_wav(audio),
        language=lang,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        beam_size=5,
        # Domain prompt nudges Whisper towards correct spelling of equipment terms (only when the
        # language is fixed: with auto-detect an English prompt could bias a Vietnamese video).
        initial_prompt=PROMPTS.get(lang or "", None),
    )
    out = []
    for s in segments:
        out.append({
            "start": round(s.start, 2),
            "end": round(s.end, 2),
            "text": s.text.strip(),
            "words": [{"w": w.word.strip(), "s": round(w.start, 2), "e": round(w.end, 2)} for w in (s.words or [])],
        })
        if duration:
            progress(min(s.end / duration, 1.0), f"Nhận dạng giọng nói: {s.end:.0f}/{duration:.0f}s")
    return {"language": info.language, "language_probability": round(info.language_probability, 3),
            "model": model_name, "segments": out}


def _ts(s: str) -> float:
    s = s.strip().replace(",", ".")
    parts = s.split(":")
    parts = [float(p) for p in parts]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def find_subtitle(video: Path) -> Path | None:
    """A subtitle file next to the video (same name, .srt/.vtt, optionally .en/.vi) is used instead of STT."""
    for suffix in (".srt", ".vtt", ".en.srt", ".en.vtt", ".vi.srt", ".vi.vtt"):
        p = video.with_name(video.stem + suffix)
        if p.exists():
            return p
    return None


def parse_subtitle(path: Path) -> dict:
    import re

    text = path.read_text(encoding="utf-8-sig", errors="replace")
    segs = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = [l for l in block.strip().split("\n") if l.strip()]
        for i, l in enumerate(lines):
            if "-->" in l:
                a, b = l.split("-->")
                body = " ".join(re.sub(r"<[^>]+>", "", x) for x in lines[i + 1:]).strip()
                if body:
                    try:
                        segs.append({"start": round(_ts(a), 2), "end": round(_ts(b.split()[0]), 2), "text": body, "words": []})
                    except ValueError:
                        pass
                break
    # de-duplicate rolling captions (YouTube auto-subs repeat lines)
    out = []
    for s in segs:
        if out and s["text"] == out[-1]["text"]:
            out[-1]["end"] = s["end"]
        else:
            out.append(s)
    lang = "vi" if ".vi." in path.name else ("en" if ".en." in path.name else "")
    return {"language": lang, "language_probability": 1.0, "model": f"subtitle:{path.name}", "segments": out}
