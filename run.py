"""Start the app: python run.py  (then open http://127.0.0.1:8765)"""
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
PORT = int(os.environ.get("SOP_PORT", "8765"))


def disable_quickedit() -> None:
    """Windows console 'QuickEdit': one click inside the black window pauses the whole server
    until a key is pressed, which looks like the web page hanging forever. Turn it off."""
    if os.name != "nt":
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        h = k32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if k32.GetConsoleMode(h, ctypes.byref(mode)):
            ENABLE_QUICK_EDIT, ENABLE_EXTENDED_FLAGS = 0x0040, 0x0080
            k32.SetConsoleMode(h, (mode.value & ~ENABLE_QUICK_EDIT) | ENABLE_EXTENDED_FLAGS)
    except Exception:  # noqa: BLE001
        pass


def quiet_windows_noise() -> None:
    """Hide harmless console noise so it doesn't look like a crash:
    - WinError 10054 tracebacks: the browser closes video streaming connections whenever you
      seek or switch pages; asyncio's Windows proactor loop prints a traceback for each.
    - huggingface_hub symlink / unauthenticated warnings while downloading the speech model."""
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_VERBOSITY", "error")
    import warnings

    warnings.filterwarnings("ignore", module="huggingface_hub")
    if os.name != "nt":
        return
    try:
        from asyncio import proactor_events

        orig = proactor_events._ProactorBasePipeTransport._call_connection_lost

        def _quiet(self, exc):
            try:
                orig(self, exc)
            except (ConnectionResetError, ConnectionAbortedError):
                pass

        proactor_events._ProactorBasePipeTransport._call_connection_lost = _quiet
    except Exception:  # noqa: BLE001
        pass


def port_busy(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def open_when_ready(url: str) -> None:
    for _ in range(600):
        if port_busy(PORT):
            print(f"  ✓ Sẵn sàng: {url}  (giữ cửa sổ này mở; Ctrl+C để tắt)\n", flush=True)
            if "--no-browser" not in sys.argv:
                webbrowser.open(url)
            return
        time.sleep(0.5)


if __name__ == "__main__":
    disable_quickedit()
    quiet_windows_noise()
    url = f"http://127.0.0.1:{PORT}"
    if port_busy(PORT):
        print(f"\n  App đã chạy sẵn ở {url} (hoặc cổng {PORT} đang bị chương trình khác dùng). Mở trình duyệt...\n")
        webbrowser.open(url)
        sys.exit(0)
    print("\n  Đang khởi động SOP Phòng sạch... (lần đầu có thể mất 1-2 phút do Windows quét thư viện mới cài)", flush=True)
    t0 = time.time()
    import uvicorn

    from app.main import app  # import here so slow first-time loading is visible, not a silent hang

    print(f"  Đã nạp thư viện sau {time.time() - t0:.0f}s, đang mở máy chủ...", flush=True)
    threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    # 127.0.0.1 only: the app is never reachable from other machines on the network.
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
