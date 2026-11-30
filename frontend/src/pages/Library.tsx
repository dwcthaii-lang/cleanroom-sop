import { useEffect, useRef, useState } from "react";
import { api, fmtSize, fmtTime } from "../api";
import type { Video } from "../types";

const STATUS: Record<string, string> = {
  new: "Chưa xử lý", queued: "Đang chờ", running: "Đang xử lý", done: "Xong", error: "Lỗi", interrupted: "Đã dừng",
};

type Browse = { path: string; parent: string | null; dirs: string[]; files: { path: string; name: string; size: number }[] };

export default function Library() {
  const [videos, setVideos] = useState<Video[]>([]);
  const [path, setPath] = useState("");
  const [recursive, setRecursive] = useState(false);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [browse, setBrowse] = useState<Browse | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = () => api.get<Video[]>("/api/videos").then(setVideos).catch((e) => setMsg(String(e.message)));
  useEffect(() => {
    load();
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, []);

  async function addPath(p = path) {
    if (!p.trim()) return;
    setBusy(true); setMsg("");
    try {
      const r = await api.post<{ added: Video[]; errors: string[] }>("/api/videos/add", { path: p, recursive });
      setMsg(`Đã thêm ${r.added.length} video.` + (r.errors.length ? ` Lỗi: ${r.errors.join("; ")}` : ""));
      setPath(""); setBrowse(null); load();
    } catch (e) { setMsg((e as Error).message); }
    setBusy(false);
  }

  async function upload(files: FileList | null) {
    if (!files) return;
    setBusy(true);
    for (const f of Array.from(files)) {
      setMsg(`Đang tải lên ${f.name}...`);
      const fd = new FormData(); fd.append("file", f);
      const r = await fetch("/api/videos/upload", { method: "POST", body: fd });
      if (!r.ok) setMsg(`Lỗi tải ${f.name}: ${(await r.json()).detail}`);
    }
    setMsg("Đã tải lên."); setBusy(false); load();
  }

  async function openBrowse(p = "") {
    try { setBrowse(await api.get<Browse>(`/api/browse?path=${encodeURIComponent(p)}`)); }
    catch (e) { setMsg((e as Error).message); }
  }

  async function remove(v: Video) {
    if (!confirm(`Xoá "${v.name}" khỏi thư viện và xoá cache phân tích? (File video gốc không bị xoá)`)) return;
    await api.del(`/api/videos/${v.id}`); load();
  }

  return (
    <main className="page">
      <section className="card add">
        <h2>Thêm video</h2>
        <p className="mute">Trỏ tới file hoặc thư mục video trên máy (mp4, mov, mkv, avi...). Video được đọc tại chỗ, không sao chép.
          Nếu cạnh video có file phụ đề cùng tên (.srt/.vtt), app sẽ dùng phụ đề thay cho nhận dạng giọng nói.</p>
        <div className="row">
          <input className="grow" placeholder="VD: C:\Users\ban\Videos\PECVD_training.mp4 hoặc C:\Users\ban\Videos\cleanroom"
                 value={path} onChange={(e) => setPath(e.target.value)} onKeyDown={(e) => e.key === "Enter" && addPath()} />
          <button onClick={() => addPath()} disabled={busy || !path}>Thêm</button>
          <button className="ghost" onClick={() => openBrowse(path)}>Duyệt thư mục…</button>
          <button className="ghost" onClick={() => fileRef.current?.click()}>Tải file lên…</button>
          <input ref={fileRef} type="file" accept="video/*,.mkv" multiple hidden onChange={(e) => upload(e.target.files)} />
        </div>
        <label className="check"><input type="checkbox" checked={recursive} onChange={(e) => setRecursive(e.target.checked)} /> Quét cả thư mục con</label>
        {msg && <p className="msg">{msg}</p>}
      </section>

      {browse && (
        <section className="card browse">
          <div className="row">
            <b className="grow mono">{browse.path || "Chọn ổ đĩa / thư mục"}</b>
            {browse.parent !== null && <button className="ghost" onClick={() => openBrowse(browse.parent || "")}>⬆ Lên</button>}
            {browse.path && <button onClick={() => addPath(browse.path)}>Thêm cả thư mục này</button>}
            <button className="ghost" onClick={() => setBrowse(null)}>Đóng</button>
          </div>
          <ul className="browse-list">
            {browse.dirs.map((d) => <li key={d}><a onClick={() => openBrowse(d)}>📁 {d.split(/[\\/]/).filter(Boolean).pop() || d}</a></li>)}
            {browse.files.map((f) => (
              <li key={f.path}><a onClick={() => addPath(f.path)}>🎞️ {f.name}</a> <span className="mute">{fmtSize(f.size)}</span></li>
            ))}
            {!browse.dirs.length && !browse.files.length && <li className="mute">Thư mục trống</li>}
          </ul>
        </section>
      )}

      <h2>Thư viện ({videos.length})</h2>
      {!videos.length && <p className="mute">Chưa có video nào.</p>}
      <div className="vlist">
        {videos.map((v) => (
          <div key={v.id} className="card vitem">
            <div className="grow">
              <a href={`#/v/${v.id}`} className="vname">{v.name}</a>
              <div className="mute small mono">{v.path}</div>
              <div className="small">
                {fmtTime(v.duration)} · {fmtSize(v.size)} · <span className={`badge s-${v.status}`}>{STATUS[v.status] || v.status}</span>
                {v.exists === false && <span className="badge s-error">File không còn ở đường dẫn này</span>}
              </div>
              {(v.status === "running" || v.status === "queued") && (
                <div className="progress"><div style={{ width: `${Math.round(v.progress * 100)}%` }} /><span>{v.message}</span></div>
              )}
              {v.status === "error" && <div className="err small">{v.error.slice(0, 300)}</div>}
            </div>
            <div className="col-actions">
              <a className="btn" href={`#/v/${v.id}`}>{v.has_sop ? "Mở SOP" : "Mở"}</a>
              <button className="ghost danger" onClick={() => remove(v)}>Xoá</button>
            </div>
          </div>
        ))}
      </div>
    </main>
  );
}
