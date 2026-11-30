"""FastAPI app: REST API + serves the built React frontend."""
from __future__ import annotations

import json
import mimetypes
import os
import platform
import re
import shutil
import sys
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, export, schema
from .config import CACHE_DIR, FRONTEND_DIST, UPLOAD_DIR, load_settings, public_settings, save_settings
from .pipeline import media, runner

# Windows reads MIME types from the registry, where .js is sometimes "text/plain"; browsers then
# refuse to run the UI's module script and the page stays blank. Force the correct types.
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")

app = FastAPI(title="Cleanroom SOP", version="1.0")
db.init()
runner.start_worker()

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def _disposition(filename: str) -> dict:
    """Content-Disposition that survives Vietnamese file names (RFC 5987)."""
    import unicodedata
    from urllib.parse import quote

    ascii_name = unicodedata.normalize("NFKD", filename.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode() or "sop"
    return {"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"}


def _video_or_404(vid: str) -> dict:
    v = db.get_video(vid)
    if not v:
        raise HTTPException(404, "Không tìm thấy video")
    return v


def _register(path: Path) -> dict:
    path = path.resolve()
    if not path.is_file():
        raise HTTPException(400, f"Không phải file: {path}")
    vid = media.video_id(path)
    try:
        meta = media.probe(path)
    except media.MediaError as e:
        raise HTTPException(400, str(e))
    db.upsert_video(vid, str(path), path.name, path.stat().st_size, meta["duration"])
    return db.get_video(vid)


# ---------- environment / settings ----------
@app.get("/api/health")
def health():
    def ver(cmd):
        p = shutil.which(cmd)
        if not p:
            return None
        try:
            out = media.run([p, "-version"]).stdout.decode(errors="replace").splitlines()[0]
            return out[:80]
        except Exception:  # noqa: BLE001
            return p
    s = load_settings()
    return {
        "python": sys.version.split()[0], "platform": platform.platform(), "cpu_count": os.cpu_count(),
        "ffmpeg": ver("ffmpeg"), "ffprobe": ver("ffprobe"),
        "provider": s["provider"], "gemini_key_set": bool(s.get("gemini_api_key")),
        "data_dir": str(CACHE_DIR.parent),
    }


@app.get("/api/settings")
def get_settings():
    return public_settings()


@app.put("/api/settings")
def put_settings(patch: dict):
    if "gemini_api_key" in patch and not patch["gemini_api_key"]:
        patch.pop("gemini_api_key")  # empty field in the form = keep the stored key
    patch.pop("gemini_backup_keys", None)  # the UI only sees masked keys; use add/remove below
    backups = list(load_settings().get("gemini_backup_keys") or [])
    add = (patch.pop("add_backup_key", "") or "").strip()
    if add and add not in backups:
        backups.append(add)
    rm = patch.pop("remove_backup_key", None)
    if isinstance(rm, int) and 0 <= rm < len(backups):
        backups.pop(rm)
    patch["gemini_backup_keys"] = backups
    save_settings(patch)
    return public_settings()


@app.post("/api/settings/test")
def test_provider():
    from .providers import get_provider
    s = load_settings()
    try:
        p = get_provider(s)
        res = p.generate_json(task="observe", system="Reply with JSON {\"ok\": true}.", parts=["ping"])
        return {"ok": True, "model": s["analysis_model"], "reply": res}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:600]}


# ---------- library ----------
class AddPath(BaseModel):
    path: str
    recursive: bool = False


@app.get("/api/videos")
def list_videos():
    vids = db.list_videos()
    for v in vids:
        v["exists"] = Path(v["path"]).exists()
        v["has_sop"] = (CACHE_DIR / v["id"] / "sop.generated.json").exists()
    return vids


@app.post("/api/videos/add")
def add_path(body: AddPath):
    p = Path(body.path.strip().strip('"')).expanduser()
    if p.is_dir():
        it = p.rglob("*") if body.recursive else p.iterdir()
        added, errors = [], []
        for f in sorted(it):
            if f.is_file() and f.suffix.lower() in media.VIDEO_EXTS:
                try:
                    added.append(_register(f))
                except HTTPException as e:
                    errors.append(f"{f.name}: {e.detail}")
        return {"added": added, "errors": errors}
    if p.is_file():
        return {"added": [_register(p)], "errors": []}
    raise HTTPException(400, f"Không tìm thấy đường dẫn: {p}")


@app.post("/api/videos/upload")
async def upload(file: UploadFile = File(...)):
    name = Path(file.filename or "video.mp4").name
    if Path(name).suffix.lower() not in media.VIDEO_EXTS:
        raise HTTPException(400, "Định dạng không hỗ trợ")
    dst = UPLOAD_DIR / name
    i = 1
    while dst.exists():
        dst = UPLOAD_DIR / f"{Path(name).stem}_{i}{Path(name).suffix}"
        i += 1
    with dst.open("wb") as f:
        while chunk := await file.read(8 * 1024 * 1024):
            f.write(chunk)
    return _register(dst)


@app.get("/api/browse")
def browse(path: str = ""):
    """Minimal folder browser so the user can point at a video folder from the UI."""
    if not path:
        if os.name == "nt":
            import string
            roots = [f"{d}:\\" for d in string.ascii_uppercase if Path(f"{d}:\\").exists()]
            home = str(Path.home())
            return {"path": "", "parent": None, "dirs": [home, str(Path.home() / "Videos"), str(Path.home() / "Downloads")] + roots, "files": []}
        path = str(Path.home())
    p = Path(path).expanduser()
    if not p.is_dir():
        raise HTTPException(400, "Không phải thư mục")
    dirs, files = [], []
    try:
        for c in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            if c.name.startswith("."):
                continue
            if c.is_dir():
                dirs.append(str(c))
            elif c.suffix.lower() in media.VIDEO_EXTS:
                files.append({"path": str(c), "name": c.name, "size": c.stat().st_size})
    except PermissionError:
        pass
    parent = str(p.parent) if p.parent != p else ""
    return {"path": str(p), "parent": parent, "dirs": dirs, "files": files}


@app.get("/api/videos/{vid}")
def video_detail(vid: str):
    v = _video_or_404(vid)
    v["exists"] = Path(v["path"]).exists()
    v["stages"] = runner.stage_status(vid)
    v["stage_labels"] = runner.STAGE_LABEL
    v["log"] = runner.get_log(vid)[-80:]
    v["meta"] = runner.read_json(CACHE_DIR / vid / "meta.json")
    v["has_edits"] = (CACHE_DIR / vid / "sop.edited.json").exists()
    return v


@app.delete("/api/videos/{vid}")
def delete_video(vid: str, cache: bool = True):
    _video_or_404(vid)
    runner.cancel(vid)
    db.delete_video(vid)
    if cache:
        shutil.rmtree(CACHE_DIR / vid, ignore_errors=True)
    return {"ok": True}


class ProcessReq(BaseModel):
    from_stage: str | None = None


@app.post("/api/videos/{vid}/process")
def process(vid: str, body: ProcessReq | None = None):
    v = _video_or_404(vid)
    if v["status"] in ("running", "queued"):
        return {"ok": True, "status": v["status"]}
    runner.enqueue(vid, body.from_stage if body else None)
    return {"ok": True}


@app.post("/api/videos/{vid}/cancel")
def cancel(vid: str):
    runner.cancel(vid)
    return {"ok": True}


@app.get("/api/videos/{vid}/stream")
def stream(vid: str):
    v = _video_or_404(vid)
    p = runner.playable_path(vid, v)
    if not p.exists():
        raise HTTPException(404, "File video không còn tồn tại")
    mt = "video/mp4" if p.suffix.lower() in (".mp4", ".m4v", ".mov") else None
    return FileResponse(p, media_type=mt)


def _artifact(vid: str, name: str, default=None):
    _video_or_404(vid)
    return runner.read_json(CACHE_DIR / vid / name, default)


@app.get("/api/videos/{vid}/transcript")
def transcript(vid: str):
    return _artifact(vid, "transcript.json", {"segments": []})


@app.get("/api/videos/{vid}/keyframes")
def keyframes(vid: str):
    return _artifact(vid, "keyframes.json", [])


@app.get("/api/videos/{vid}/observations")
def observations(vid: str):
    return _artifact(vid, "observations.json", [])


@app.get("/api/videos/{vid}/frames/{name}")
def frame(vid: str, name: str, thumb: bool = False):
    if not SAFE_NAME.match(name):
        raise HTTPException(400, "Tên không hợp lệ")
    base = CACHE_DIR / vid / "keyframes"
    p = (base / "thumbs" / name) if thumb and (base / "thumbs" / name).exists() else base / name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


def _load_sop(vid: str) -> tuple[dict | None, bool]:
    d = CACHE_DIR / vid
    edited = runner.read_json(d / "sop.edited.json")
    if edited:
        return edited, True
    return runner.read_json(d / "sop.generated.json"), False


@app.get("/api/videos/{vid}/sop")
def get_sop(vid: str):
    _video_or_404(vid)
    sop, edited = _load_sop(vid)
    return {"sop": sop, "edited": edited}


@app.put("/api/videos/{vid}/sop")
def put_sop(vid: str, sop: dict):
    _video_or_404(vid)
    try:
        clean = schema.normalize(sop)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"SOP không hợp lệ: {e}")
    runner.write_json(CACHE_DIR / vid / "sop.edited.json", clean)
    return {"ok": True, "sop": clean}


@app.delete("/api/videos/{vid}/sop/edits")
def revert_sop(vid: str):
    _video_or_404(vid)
    p = CACHE_DIR / vid / "sop.edited.json"
    if p.exists():
        p.replace(CACHE_DIR / vid / "sop.edited.bak.json")
    sop, edited = _load_sop(vid)
    return {"sop": sop, "edited": edited}


@app.get("/api/videos/{vid}/export")
def export_sop(vid: str, fmt: str = "html"):
    v = _video_or_404(vid)
    sop, _ = _load_sop(vid)
    if not sop:
        raise HTTPException(404, "Chưa có SOP. Hãy xử lý video trước.")
    stem = re.sub(r"[^\w.-]+", "_", Path(v["name"]).stem)[:60] or "sop"
    kf = CACHE_DIR / vid / "keyframes"
    if fmt == "json":
        return Response(json.dumps(sop, ensure_ascii=False, indent=1), media_type="application/json",
                        headers=_disposition(f"{stem}_SOP.json"))
    if fmt == "md":
        return Response(export.markdown_zip(sop, kf), media_type="application/zip",
                        headers=_disposition(f"{stem}_SOP_markdown.zip"))
    if fmt == "full":
        d = CACHE_DIR / vid
        md = export.full_markdown(sop, kf, runner.read_json(d / "transcript.json", {"segments": []}),
                                  runner.read_json(d / "keyframes.json", []), runner.read_json(d / "observations.json", []))
        return Response(md.encode("utf-8"), media_type="text/markdown; charset=utf-8",
                        headers=_disposition(f"{stem}_SOP.md"))
    if fmt == "html":
        return Response(export.to_html(sop, kf), media_type="text/html; charset=utf-8",
                        headers=_disposition(f"{stem}_SOP.html"))
    if fmt == "preview":
        return HTMLResponse(export.to_html(sop, kf))
    raise HTTPException(400, "fmt phải là full | html | md | json | preview")


@app.get("/api/schema")
def sop_schema():
    return JSONResponse(schema.json_schema())


@app.get("/api/glossary")
def all_terms():
    with db._lock:
        rows = db._conn.execute("SELECT data FROM terms ORDER BY key").fetchall()
    return [json.loads(r["data"]) for r in rows]


# ---------- frontend ----------
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        f = FRONTEND_DIST / full_path
        if full_path and f.is_file():
            return FileResponse(f)
        return FileResponse(FRONTEND_DIST / "index.html")
else:
    @app.get("/", include_in_schema=False)
    def no_frontend():
        return HTMLResponse("<p>Chưa build giao diện (frontend/dist). Xem README.</p>")
