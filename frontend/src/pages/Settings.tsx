import { useEffect, useState } from "react";
import { api } from "../api";

type S = Record<string, string | number | boolean | string[]>;

export default function Settings() {
  const [s, setS] = useState<S | null>(null);
  const [health, setHealth] = useState<S | null>(null);
  const [key, setKey] = useState("");
  const [backup, setBackup] = useState("");
  const [msg, setMsg] = useState("");
  const [test, setTest] = useState("");

  useEffect(() => {
    api.get<S>("/api/settings").then(setS);
    api.get<S>("/api/health").then(setHealth);
  }, []);
  if (!s) return <main className="page">Đang tải…</main>;
  const set = (k: string, v: string | number | boolean) => setS({ ...s, [k]: v });
  const backups = (s.gemini_backup_keys as string[]) || [];
  async function backupOp(body: S) {
    const r = await api.put<S>("/api/settings", body);
    setS({ ...s, gemini_backup_keys: r.gemini_backup_keys }); setBackup("");
  }

  async function save() {
    const patch: S = { ...s };
    delete patch.gemini_api_key_set;
    delete patch.gemini_backup_keys;
    patch.gemini_api_key = key;
    for (const k of ["requests_per_minute", "frames_per_call", "request_timeout_s", "max_terms", "scene_threshold", "local_change_threshold", "max_gap_s"])
      patch[k] = Number(patch[k]);
    const r = await api.put<S>("/api/settings", patch);
    setS(r); setKey(""); setMsg("Đã lưu cài đặt.");
    api.get<S>("/api/health").then(setHealth);
  }
  async function runTest() {
    setTest("Đang thử gọi mô hình…");
    const r = await api.post<{ ok: boolean; error?: string; model?: string }>("/api/settings/test");
    setTest(r.ok ? `✓ Kết nối được với ${r.model}` : `✗ ${r.error}`);
  }

  const field = (k: string, label: string, help?: string, type = "text") => (
    <label className="field">
      <span>{label}</span>
      <input type={type} value={String(s[k] ?? "")} onChange={(e) => set(k, e.target.value)} />
      {help && <small className="mute">{help}</small>}
    </label>
  );

  return (
    <main className="page narrow">
      <h2>Cài đặt</h2>
      {health && (
        <section className="card small">
          <b>Môi trường:</b> Python {String(health.python)} · {String(health.platform)} · {String(health.cpu_count)} luồng CPU
          <div>ffmpeg: {health.ffmpeg ? <span className="ok">{String(health.ffmpeg)}</span> : <span className="err">CHƯA CÀI – xem README</span>}</div>
          <div className="mute mono">Dữ liệu/cache: {String(health.data_dir)}</div>
        </section>
      )}

      <section className="card">
        <h3>AI phân tích</h3>
        <label className="field">
          <span>Nhà cung cấp</span>
          <select value={String(s.provider)} onChange={(e) => set("provider", e.target.value)}>
            <option value="gemini">Google Gemini (free tier)</option>
            <option value="mock">Offline (không AI, chỉ để thử giao diện)</option>
          </select>
        </label>
        <label className="field">
          <span>Gemini API key {s.gemini_api_key_set ? <b className="ok">(đã lưu)</b> : <b className="err">(chưa có)</b>}</span>
          <input type="password" placeholder={s.gemini_api_key_set ? "Để trống = giữ key cũ" : "Dán key từ Google AI Studio"}
                 value={key} onChange={(e) => setKey(e.target.value)} />
          <small className="mute">Lấy miễn phí tại <a href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer">aistudio.google.com/apikey</a>.
            Key chỉ lưu trong data/settings.json trên máy bạn.</small>
        </label>
        <div className="field">
          <span>Key dự phòng ({backups.length})</span>
          {backups.map((k, i) => (
            <div key={i} className="row small"><span className="mono">Key #{i + 2}: {k}</span>
              <button className="link danger" onClick={() => backupOp({ remove_backup_key: i })}>xoá</button></div>
          ))}
          <div className="row">
            <input className="grow" type="password" placeholder="Dán thêm key dự phòng" value={backup} onChange={(e) => setBackup(e.target.value)} />
            <button className="ghost" disabled={!backup.trim()} onClick={() => backupOp({ add_backup_key: backup })}>Thêm key</button>
          </div>
          <small className="mute">Khi key đang dùng hết quota miễn phí trong ngày hoặc bị lỗi, app tự chuyển sang key tiếp theo.
            Các key trong <b>cùng một project</b> Google dùng chung quota, nên mỗi key nên tạo ở <b>project khác nhau</b>
            (trong AI Studio: Create API key → Create API key in new project).</small>
        </div>
        {field("analysis_model", "Mô hình đọc khung hình", "Tên model trong AI Studio. Google đổi tên model free thường xuyên; nếu báo 404 hãy kiểm tra danh sách ở aistudio.google.com/rate-limit.")}
        {field("synthesis_model", "Mô hình tổng hợp SOP + thuật ngữ")}
        {field("fallback_model", "Mô hình dự phòng khi hết quota")}
        {field("requests_per_minute", "Giới hạn số request/phút", "Free tier giới hạn theo phút và theo ngày. Để thấp (5–10) cho an toàn.", "number")}
        {field("frames_per_call", "Số khung hình mỗi request", "Gộp nhiều khung vào 1 request để tiết kiệm quota (6–10).", "number")}
        {field("request_timeout_s", "Thời gian chờ tối đa mỗi request (giây)", "Quá thời gian này sẽ tự thử lại, không bị treo.", "number")}
        <label className="check"><input type="checkbox" checked={!!s.zoom_pass} onChange={(e) => set("zoom_pass", e.target.checked)} /> Phóng to vùng màn hình/đèn khi chữ quá nhỏ (tốn thêm request)</label>
        <div className="row"><button className="ghost" onClick={runTest}>Kiểm tra kết nối</button><span className="small">{test}</span></div>
      </section>

      <section className="card">
        <h3>Nhận dạng giọng nói (chạy trên máy)</h3>
        <label className="field">
          <span>Mô hình faster-whisper</span>
          <select value={String(s.stt_model)} onChange={(e) => set("stt_model", e.target.value)}>
            <option value="base">base – nhanh nhất, kém chính xác</option>
            <option value="small">small – cân bằng (đề xuất cho CPU)</option>
            <option value="medium">medium – chính xác hơn, chậm ~3 lần</option>
            <option value="large-v3">large-v3 – tốt nhất, rất chậm trên CPU</option>
          </select>
        </label>
        <label className="field">
          <span>Ngôn ngữ video</span>
          <select value={String(s.stt_language)} onChange={(e) => set("stt_language", e.target.value)}>
            <option value="auto">Tự nhận dạng</option><option value="en">Tiếng Anh</option><option value="vi">Tiếng Việt</option>
          </select>
        </label>
      </section>

      <section className="card">
        <h3>Tra cứu & phát hiện mốc</h3>
        <label className="check"><input type="checkbox" checked={!!s.web_search} onChange={(e) => set("web_search", e.target.checked)} /> Tra thuật ngữ trên web (DuckDuckGo)</label>
        {field("max_terms", "Số thuật ngữ tối đa mỗi video", undefined, "number")}
        {field("scene_threshold", "Ngưỡng chuyển cảnh (0–1)", "Thấp hơn = nhạy hơn. Mặc định 0.08.", "number")}
        {field("local_change_threshold", "Ngưỡng đổi màu/độ sáng cục bộ", "Thấp hơn = bắt được thay đổi đèn nhỏ hơn. Mặc định 18.", "number")}
        {field("max_gap_s", "Khoảng cách tối đa giữa 2 khung (giây)", undefined, "number")}
      </section>
      <div className="row"><button onClick={save}>Lưu cài đặt</button><span className="ok">{msg}</span></div>
    </main>
  );
}
