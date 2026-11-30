import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, fmtTime } from "../api";
import Frames from "../components/Frames";
import Glossary from "../components/Glossary";
import Lightbox from "../components/Lightbox";
import Overview from "../components/Overview";
import SopTable from "../components/SopTable";
import Transcript from "../components/Transcript";
import type { Keyframe, Observation, Segment, SOP, VideoDetail } from "../types";

type Tab = "sop" | "overview" | "glossary" | "transcript" | "frames";
const TABS: [Tab, string][] = [["sop", "Các bước SOP"], ["overview", "Tổng quan & an toàn"], ["glossary", "Thuật ngữ"], ["transcript", "Transcript"], ["frames", "Khung hình"]];

export default function Workspace({ vid }: { vid: string }) {
  const [v, setV] = useState<VideoDetail | null>(null);
  const [sop, setSop] = useState<SOP | null>(null);
  const [edited, setEdited] = useState(false);
  const [save, setSave] = useState<"" | "saving" | "saved" | "error">("");
  const [tab, setTab] = useState<Tab>("sop");
  const [cur, setCur] = useState(0);
  const [segs, setSegs] = useState<Segment[]>([]);
  const [lang, setLang] = useState("");
  const [kfs, setKfs] = useState<Keyframe[]>([]);
  const [obs, setObs] = useState<Record<string, Observation>>({});
  const [sel, setSel] = useState<[number, number] | null>(null);
  const [zoom, setZoom] = useState<{ src: string; cap: string } | null>(null);
  const [fromStage, setFromStage] = useState("");
  const [showLog, setShowLog] = useState(false);
  const videoRef = useRef<HTMLVideoElement>(null);
  const saveTimer = useRef<number | undefined>(undefined);
  const lastStatus = useRef("");
  const lastStage = useRef("");

  const loadArtifacts = useCallback(async () => {
    const [s, t, k, o] = await Promise.all([
      api.get<{ sop: SOP | null; edited: boolean }>(`/api/videos/${vid}/sop`),
      api.get<{ segments: Segment[]; language?: string }>(`/api/videos/${vid}/transcript`),
      api.get<Keyframe[]>(`/api/videos/${vid}/keyframes`),
      api.get<Observation[]>(`/api/videos/${vid}/observations`),
    ]);
    setSop(s.sop); setEdited(s.edited); setSegs(t.segments || []); setLang(t.language || ""); setKfs(k || []);
    setObs(Object.fromEntries((o || []).map((x) => [x.id, x])));
  }, [vid]);

  useEffect(() => {
    let stop = false;
    const poll = async () => {
      try {
        const d = await api.get<VideoDetail>(`/api/videos/${vid}`);
        if (stop) return;
        setV(d);
        if (lastStatus.current && lastStatus.current !== d.status && d.status !== "running") loadArtifacts();
        if (d.status === "running" && lastStage.current && d.stage !== lastStage.current) loadArtifacts();
        lastStatus.current = d.status;
        lastStage.current = d.stage;
      } catch { /* server restarting */ }
    };
    poll(); loadArtifacts();
    const t = setInterval(poll, 1500);
    return () => { stop = true; clearInterval(t); };
  }, [vid, loadArtifacts]);

  const sopRef = useRef<SOP | null>(null);
  useEffect(() => { sopRef.current = sop; }, [sop]);
  const mutate = useCallback((fn: (s: SOP) => void) => {
    const prev = sopRef.current;
    if (!prev) return;
    const next = structuredClone(prev);
    fn(next);
    let n = 1;
    next.sections.forEach((sec) => sec.steps.forEach((st) => { st.no = n++; }));
    sopRef.current = next;
    setSop(next);
    setSave("saving");
    window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(async () => {
      try { await api.put(`/api/videos/${vid}/sop`, sopRef.current); setSave("saved"); setEdited(true); }
      catch { setSave("error"); }
    }, 700);
  }, [vid]);

  const seek = (t: number) => {
    const el = videoRef.current;
    if (!el) return;
    el.currentTime = Math.max(0, t - 0.3);
    el.play().catch(() => undefined);
    el.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };

  const markers = useMemo(() => {
    if (!sop || !v?.duration) return [];
    return sop.sections.flatMap((s) => s.steps.map((st) => ({ t: st.t_start, no: st.no, kind: s.kind })));
  }, [sop, v?.duration]);

  async function process(from?: string) {
    await api.post(`/api/videos/${vid}/process`, { from_stage: from || null });
    lastStatus.current = "queued";
  }
  async function revert() {
    if (!confirm("Bỏ mọi chỉnh sửa và quay về bản AI tạo? (Bản sửa được lưu dự phòng thành sop.edited.bak.json)")) return;
    const r = await api.del<{ sop: SOP; edited: boolean }>(`/api/videos/${vid}/sop/edits`);
    setSop(r.sop); setEdited(r.edited);
  }

  if (!v) return <main className="page">Đang tải…</main>;
  const running = v.status === "running" || v.status === "queued";
  const stageNames = Object.keys(v.stages || {});
  const selLabel = sel && sop ? `bước ${sop.sections[sel[0]]?.steps[sel[1]]?.no}` : "";

  return (
    <main className="workspace">
      <div className="ws-head">
        <a href="#/" className="link">← Thư viện</a>
        <h2 className="grow" title={v.path}>{v.name}</h2>
        {running ? (
          <button className="ghost danger" onClick={() => api.post(`/api/videos/${vid}/cancel`)}>Dừng</button>
        ) : (
          <>
            <button onClick={() => process()}>{v.status === "done" ? "Xử lý lại (dùng cache)" : v.status === "interrupted" || v.status === "error" ? "Chạy tiếp" : "Xử lý video"}</button>
            <select value={fromStage} onChange={(e) => setFromStage(e.target.value)} title="Chạy lại từ một bước, bỏ qua cache của bước đó trở đi">
              <option value="">Chạy lại từ bước…</option>
              {stageNames.map((s) => <option key={s} value={s}>{v.stage_labels[s]}</option>)}
            </select>
            {fromStage && <button className="ghost" onClick={() => { process(fromStage); setFromStage(""); }}>Chạy</button>}
          </>
        )}
        {sop && (
          <div className="export">
            <a className="btn" href={`/api/videos/${vid}/export?fmt=full`}
               title="Một file Markdown duy nhất: SOP kèm mốc thời gian từng bước, ảnh, quan sát 3 nguồn và lời thoại đầy đủ">Export</a>
            <span className="small mute">Khác:</span>
            <a className="btn ghost" href={`/api/videos/${vid}/export?fmt=html`}>HTML</a>
            <a className="btn ghost" href={`/api/videos/${vid}/export?fmt=md`}>Markdown (.zip)</a>
            <a className="btn ghost" href={`/api/videos/${vid}/export?fmt=json`}>JSON</a>
            <a className="btn ghost" href={`/api/videos/${vid}/export?fmt=preview`} target="_blank" rel="noreferrer">Xem / In</a>
          </div>
        )}
      </div>

      <div className="stages">
        {stageNames.map((s) => (
          <span key={s} className={`stage st-${v.stages[s]} ${running && v.stage === s ? "now" : ""}`}>{v.stage_labels[s]}</span>
        ))}
        <button className="link small" onClick={() => setShowLog(!showLog)}>{showLog ? "Ẩn nhật ký" : "Nhật ký"}</button>
      </div>
      {running && <div className="progress big"><div style={{ width: `${Math.round(v.progress * 100)}%` }} /><span>{Math.round(v.progress * 100)}% · {v.message}</span></div>}
      {v.status === "error" && <div className="card err">Lỗi: {v.error}</div>}
      {v.exists === false && <div className="card err">Không tìm thấy file video tại {v.path}. Hãy thêm lại video từ đường dẫn mới.</div>}
      {showLog && <pre className="log">{v.log.join("\n")}</pre>}

      <div className="ws-body">
        <div className="ws-left">
          <video ref={videoRef} src={`/api/videos/${vid}/stream`} controls preload="metadata"
                 onTimeUpdate={(e) => setCur((e.target as HTMLVideoElement).currentTime)} />
          {v.duration ? (
            <div className="timeline" onClick={(e) => {
              const r = (e.currentTarget as HTMLDivElement).getBoundingClientRect();
              seek(((e.clientX - r.left) / r.width) * (v.duration || 0));
            }}>
              <div className="playhead" style={{ left: `${(cur / v.duration) * 100}%` }} />
              {markers.map((m) => (
                <div key={m.no} className={`mark k-${m.kind}`} style={{ left: `${(m.t / (v.duration || 1)) * 100}%` }} title={`Bước ${m.no} · ${fmtTime(m.t)}`}
                     onClick={(e) => { e.stopPropagation(); seek(m.t); const el = document.querySelector(`tr.active`); el?.scrollIntoView({ block: "center" }); }} />
              ))}
            </div>
          ) : null}
          <div className="small mute">{fmtTime(cur)} / {fmtTime(v.duration)} {v.meta ? `· ${v.meta.width}×${v.meta.height} · ${v.meta.fps.toFixed(0)} fps` : ""}</div>
          {sop && (
            <div className="steplist">
              {sop.sections.flatMap((s, si) => s.steps.map((st, i) => {
                const next = s.steps[i + 1]?.t_start ?? (st.t_end || st.t_start + 5);
                const act = cur >= st.t_start && cur < next;
                return (
                  <div key={`${si}-${i}`} className={`sl ${act ? "active" : ""}`} onClick={() => { seek(st.t_start); setSel([si, i]); setTab("sop"); setTimeout(() => document.getElementById(`step-${si}-${i}`)?.scrollIntoView({ block: "center", behavior: "smooth" }), 50); }}>
                    <span className="ts">{fmtTime(st.t_start)}</span> <b>{st.no}.</b> {st.action.vi || st.action.en}
                  </div>
                );
              }))}
            </div>
          )}
        </div>

        <div className="ws-right">
          <div className="tabs">
            {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}
            <span className="grow" />
            {sop && <span className={`savestate ${save}`}>{save === "saving" ? "Đang lưu…" : save === "saved" ? "✓ Đã lưu" : save === "error" ? "Lỗi lưu!" : edited ? "Bản đã hiệu đính" : "Bản AI tạo"}</span>}
            {edited && <button className="link small" onClick={revert}>Khôi phục bản AI</button>}
          </div>
          {!sop && tab !== "transcript" && tab !== "frames" ? (
            <div className="card empty">
              {running ? <p>Đang xử lý… Bảng SOP sẽ hiện khi xong. Trong lúc chờ bạn có thể xem Transcript và Khung hình khi các bước đó hoàn tất.</p>
                : <p>Video chưa được xử lý. Bấm <b>Xử lý video</b>. Video 15 phút trên CPU thường mất 10–25 phút (phần lớn là nhận dạng giọng nói và chờ giới hạn tốc độ của Gemini free tier).</p>}
            </div>
          ) : tab === "sop" && sop ? (
            <SopTable vid={vid} sop={sop} current={cur} selected={sel} onSeek={seek} onSelect={setSel} mutate={mutate}
                      onZoom={(src, cap) => setZoom({ src, cap })} />
          ) : tab === "overview" && sop ? (
            <Overview sop={sop} mutate={mutate} />
          ) : tab === "glossary" && sop ? (
            <Glossary sop={sop} mutate={mutate} onSeek={seek} />
          ) : tab === "transcript" ? (
            <Transcript segments={segs} current={cur} onSeek={seek} language={lang} />
          ) : tab === "frames" ? (
            <Frames vid={vid} keyframes={kfs} obs={obs} onSeek={seek} onZoom={(src, cap) => setZoom({ src, cap })} selectedLabel={selLabel}
                    onAssign={sel && sop ? (id) => mutate((s) => { const st = s.sections[sel[0]].steps[sel[1]]; if (!st.keyframes.includes(id)) st.keyframes.push(id); st.edited = true; }) : null} />
          ) : null}
        </div>
      </div>
      <Lightbox src={zoom?.src || null} caption={zoom?.cap} onClose={() => setZoom(null)} />
    </main>
  );
}
