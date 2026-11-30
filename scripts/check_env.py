"""Kiểm tra môi trường trước khi cài/chạy. Chạy: python scripts/check_env.py"""
from __future__ import annotations

import importlib
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ok_all = True


def line(ok: bool | None, label: str, detail: str = "") -> None:
    global ok_all
    mark = {True: "[OK]  ", False: "[LỖI]", None: "[!]   "}[ok]
    if ok is False:
        ok_all = False
    print(f"{mark} {label}" + (f" – {detail}" if detail else ""))


print(f"Hệ điều hành: {platform.platform()} · CPU: {os.cpu_count()} luồng")
v = sys.version_info
line(v >= (3, 10) and v < (3, 14), f"Python {v.major}.{v.minor}.{v.micro}",
     "" if (3, 10) <= v < (3, 14) else "cần Python 3.10–3.13 (khuyên dùng 3.12)")

for tool in ("ffmpeg", "ffprobe"):
    p = shutil.which(tool)
    if p:
        out = subprocess.run([p, "-version"], capture_output=True, text=True).stdout.splitlines()[0]
        line(True, tool, out[:70])
    else:
        line(False, tool, "chưa có trong PATH. Windows: winget install -e --id Gyan.FFmpeg rồi mở lại cửa sổ lệnh")

free = shutil.disk_usage(ROOT).free / 1e9
line(free > 5, f"Dung lượng trống {free:.1f} GB", "" if free > 5 else "nên có ≥ 5 GB cho model và cache")

try:
    import ctypes  # noqa: F401
    mem = None
    if os.name == "nt":
        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong),
                        ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
        ms = MS(); ms.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
        mem = ms.ullTotalPhys / 1e9
    elif hasattr(os, "sysconf"):
        mem = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    if mem:
        line(mem >= 8, f"RAM {mem:.0f} GB", "" if mem >= 8 else "ít RAM: dùng model nhận dạng 'base' hoặc 'small'")
except Exception:  # noqa: BLE001
    pass

nv = shutil.which("nvidia-smi")
line(None, "GPU NVIDIA: " + ("có" if nv else "không có"), "app chạy nhận dạng giọng nói bằng CPU (đủ dùng cho video ≤ 15 phút)")

missing = []
for mod in ("fastapi", "uvicorn", "cv2", "numpy", "faster_whisper", "google.genai", "ddgs", "pydantic", "multipart"):
    try:
        importlib.import_module(mod)
    except Exception:  # noqa: BLE001
        missing.append(mod)
line(not missing, "Thư viện Python", ("thiếu: " + ", ".join(missing) + " → chạy setup.bat hoặc pip install -r requirements.txt") if missing else "đủ")

dist = ROOT / "frontend" / "dist" / "index.html"
line(dist.exists(), "Giao diện đã build (frontend/dist)", "" if dist.exists() else "thiếu: cần Node.js để build (xem README)")

for host in ("generativelanguage.googleapis.com", "huggingface.co", "duckduckgo.com"):
    try:
        socket.create_connection((host, 443), timeout=4).close()
        line(True, f"Mạng tới {host}")
    except OSError:
        line(None, f"Không kết nối được {host}", "cần mạng cho Gemini / tải model lần đầu / tra thuật ngữ")

key = os.environ.get("GEMINI_API_KEY")
settings = ROOT / "data" / "settings.json"
has_key = bool(key)
if settings.exists():
    import json
    try:
        has_key = has_key or bool(json.loads(settings.read_text(encoding="utf-8")).get("gemini_api_key"))
    except ValueError:
        pass
line(None if not has_key else True, "Gemini API key", "đã có" if has_key else "chưa có: nhập trong trang Cài đặt của app")

print("\nKết luận:", "SẴN SÀNG" if ok_all else "CẦN SỬA CÁC MỤC [LỖI] Ở TRÊN")
sys.exit(0 if ok_all else 1)
