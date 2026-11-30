"""ffmpeg / ffprobe helpers."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

BROWSER_VIDEO_CODECS = {"h264", "vp8", "vp9", "av1"}
BROWSER_CONTAINERS = {".mp4", ".webm", ".m4v", ".mov"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".wmv", ".flv", ".mts", ".m2ts"}

# On Windows, hide the console window that each ffmpeg call would otherwise flash.
_CREATE_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class MediaError(RuntimeError):
    pass


def ffmpeg_bin() -> str:
    p = shutil.which("ffmpeg")
    if not p:
        raise MediaError("Không tìm thấy ffmpeg. Hãy cài ffmpeg và thêm vào PATH (xem README).")
    return p


def ffprobe_bin() -> str:
    p = shutil.which("ffprobe")
    if not p:
        raise MediaError("Không tìm thấy ffprobe (đi kèm ffmpeg).")
    return p


def run(cmd: list[str], capture: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=_CREATE_FLAGS,
    )
    if proc.returncode != 0:
        tail = proc.stderr.decode("utf-8", "replace")[-1500:]
        raise MediaError(f"Lệnh lỗi: {' '.join(cmd[:4])} ...\n{tail}")
    return proc


def video_id(path: Path) -> str:
    """Stable id from size + first/last 4 MB: fast even for big files, survives renames."""
    size = path.stat().st_size
    h = hashlib.sha256(str(size).encode())
    chunk = 4 * 1024 * 1024
    with path.open("rb") as f:
        h.update(f.read(chunk))
        if size > chunk:
            f.seek(max(size - chunk, 0))
            h.update(f.read(chunk))
    return h.hexdigest()[:16]


def probe(path: Path) -> dict:
    out = run([ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    data = json.loads(out.stdout)
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not v:
        raise MediaError("File không có luồng video.")
    fr = v.get("avg_frame_rate") or v.get("r_frame_rate") or "30/1"
    try:
        num, den = fr.split("/")
        fps = float(num) / float(den) if float(den) else 30.0
    except (ValueError, ZeroDivisionError):
        fps = 30.0
    duration = float(data.get("format", {}).get("duration") or v.get("duration") or 0)
    return {
        "duration": duration,
        "width": int(v.get("width", 0)),
        "height": int(v.get("height", 0)),
        "fps": fps,
        "vcodec": v.get("codec_name"),
        "pix_fmt": v.get("pix_fmt"),
        "has_audio": a is not None,
        "acodec": a.get("codec_name") if a else None,
    }


def needs_proxy(path: Path, meta: dict) -> bool:
    return (
        path.suffix.lower() not in BROWSER_CONTAINERS
        or meta.get("vcodec") not in BROWSER_VIDEO_CODECS
        or (meta.get("pix_fmt") or "yuv420p") not in ("yuv420p", "yuvj420p")
    )


def make_proxy(src: Path, dst: Path) -> None:
    """Browser-playable H.264 copy. Keeps native resolution (keyframes are taken from the original)."""
    tmp = dst.with_suffix(".tmp.mp4")
    run([
        ffmpeg_bin(), "-y", "-v", "error", "-i", str(src),
        "-map", "0:v:0", "-map", "0:a:0?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp),
    ], capture=False)
    tmp.replace(dst)


def extract_audio(src: Path, dst: Path) -> None:
    tmp = dst.with_suffix(".tmp.wav")
    run([ffmpeg_bin(), "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "pcm_s16le", str(tmp)], capture=False)
    tmp.replace(dst)


def extract_frame(src: Path, t: float, dst: Path, max_width: int | None = None, quality: int = 2) -> None:
    """Accurate seek (-ss after a coarse pre-seek) at native resolution unless max_width is set."""
    pre = max(t - 3.0, 0.0)
    vf = ["-vf", f"scale='min({max_width},iw)':-2"] if max_width else []
    run([
        ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{pre:.3f}", "-i", str(src),
        "-ss", f"{t - pre:.3f}", "-frames:v", "1", *vf, "-q:v", str(quality), str(dst),
    ], capture=False)
    if not dst.exists():
        raise MediaError(f"Không trích được khung hình tại {t:.2f}s")


def scene_changes(src: Path, threshold: float) -> list[tuple[float, float]]:
    """Global scene-change timestamps via ffmpeg's scene score. Returns [(t, score)]."""
    proc = subprocess.run(
        [ffmpeg_bin(), "-hide_banner", "-v", "info", "-i", str(src), "-an",
         "-vf", f"scale=320:-2,select='gt(scene,{threshold})',metadata=print", "-f", "null", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_CREATE_FLAGS,
    )
    text = proc.stderr.decode("utf-8", "replace")
    out: list[tuple[float, float]] = []
    t = None
    for line in text.splitlines():
        if "pts_time:" in line:
            try:
                t = float(line.split("pts_time:")[1].split()[0])
            except (IndexError, ValueError):
                t = None
        elif "lavfi.scene_score=" in line and t is not None:
            try:
                out.append((t, float(line.split("lavfi.scene_score=")[1].strip())))
            except ValueError:
                pass
            t = None
    return out


def imread(path: Path):
    """cv2.imread that also works with non-ASCII (e.g. Vietnamese) paths on Windows."""
    import cv2
    import numpy as np

    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except (FileNotFoundError, OSError):
        return None
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def iter_frames(src: Path, fps: float, width: int, height: int):
    """Decode frames with ffmpeg (not OpenCV) so any codec and any path (unicode) works.
    Yields (t, bgr ndarray[height, width, 3])."""
    import numpy as np

    proc = subprocess.Popen(
        [ffmpeg_bin(), "-v", "error", "-i", str(src), "-an", "-vf", f"fps={fps},scale={width}:{height}",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_CREATE_FLAGS,
    )
    size = width * height * 3
    i = 0
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield i / fps, np.frombuffer(buf, np.uint8).reshape(height, width, 3)
            i += 1
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()
