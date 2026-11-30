"""Start the app: python run.py  (then open http://127.0.0.1:8765)"""
import os
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
PORT = int(os.environ.get("SOP_PORT", "8765"))

if __name__ == "__main__":
    import uvicorn

    url = f"http://127.0.0.1:{PORT}"
    print(f"\n  SOP Phong sach dang chay tai {url}  (Ctrl+C de dung)\n")
    if "--no-browser" not in sys.argv:
        threading.Timer(2.0, lambda: webbrowser.open(url)).start()
    # 127.0.0.1 only: the app is never reachable from other machines on the network.
    uvicorn.run("app.main:app", host="127.0.0.1", port=PORT, log_level="warning")
