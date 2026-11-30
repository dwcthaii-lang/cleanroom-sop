import { fmtTime, frameUrl } from "../api";
import type { Indicator, Note, Param, SOP, Step } from "../types";
import { AutoText, LinesEdit } from "./Editable";

const KIND: Record<string, string> = {
  preparation: "Chuẩn bị", operation: "Vận hành", shutdown: "Tắt máy", standby: "Trạng thái chờ", troubleshooting: "Xử lý sự cố",
};
const NOTE_TYPES: Record<string, string> = { warning: "⚠️ Cảnh báo", caution: "⚠️ Thận trọng", tip: "💡 Mẹo", common_error: "❌ Lỗi thường gặp", note: "📝 Lưu ý" };

const paramToLine = (p: Param) => `${p.name}: ${p.value} ${p.unit}`.trim();
function lineToParam(l: string): Param {
  const [name, rest = ""] = l.split(/:(.*)/s);
  const m = rest.trim().match(/^(\S+)\s*(.*)$/);
  return { name: name.trim(), value: m ? m[1] : rest.trim(), unit: m ? m[2].trim() : "" };
}
const indToLine = (i: Indicator) => [i.name, i.color, i.state].join(" | ");
function lineToInd(l: string): Indicator {
  const [name = "", color = "", state = ""] = l.split("|").map((x) => x.trim());
  return { name, color, state };
}

type Props = {
  vid: string; sop: SOP; current: number; selected: [number, number] | null;
  onSeek: (t: number) => void; onSelect: (s: [number, number]) => void;
  mutate: (fn: (s: SOP) => void) => void; onZoom: (src: string, cap: string) => void;
};

export default function SopTable({ vid, sop, current, selected, onSeek, onSelect, mutate, onZoom }: Props) {
  const upd = (si: number, i: number, fn: (st: Step) => void) =>
    mutate((s) => { const st = s.sections[si].steps[i]; fn(st); st.edited = true; });

  const blank = (t: number): Step => ({
    no: 0, t_start: t, t_end: null, keyframes: [], action: { en: "", vi: "" },
    checks: { screen_text: [], parameters: [], indicators: [] }, notes: [],
    evidence: { speech: "", screen: "", action: "" }, confidence: 1, edited: true,
  });

  return (
    <div className="sop">
      {sop.sections.map((sec, si) => (
        <section key={si} className="sop-sec">
          <div className="sec-head">
            <select value={sec.kind} onChange={(e) => mutate((s) => { s.sections[si].kind = e.target.value; })}>
              {Object.entries(KIND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <AutoText className="h" value={sec.title.vi} placeholder="Tiêu đề (VI)"
                      onChange={(v) => mutate((s) => { s.sections[si].title.vi = v; })} />
            <AutoText className="h en" value={sec.title.en} placeholder="Title (EN)"
                      onChange={(v) => mutate((s) => { s.sections[si].title.en = v; })} />
          </div>
          <div className="tablewrap">
            <table className="steps">
              <thead><tr><th>#</th><th>Thời điểm</th><th>Ảnh</th><th>Hành động (VI / EN)</th><th>Màn hình · Thông số · Đèn báo</th><th>Lưu ý / Cảnh báo</th><th /></tr></thead>
              <tbody>
                {sec.steps.map((st, i) => {
                  const next = sec.steps[i + 1]?.t_start ?? st.t_end ?? st.t_start + 5;
                  const active = current >= st.t_start && current < next;
                  const isSel = selected?.[0] === si && selected?.[1] === i;
                  return (
                    <tr key={i} className={`${active ? "active" : ""} ${isSel ? "selected" : ""}`} onClick={() => onSelect([si, i])}
                        id={`step-${si}-${i}`}>
                      <td className="no">{st.no}{st.edited && <div className="tiny mute" title="Đã hiệu đính">✎</div>}</td>
                      <td>
                        <button className="ts" onClick={(e) => { e.stopPropagation(); onSeek(st.t_start); }}>▶ {fmtTime(st.t_start)}</button>
                        <input className="tnum" type="number" step="0.1" value={st.t_start}
                               onChange={(e) => upd(si, i, (x) => { x.t_start = Number(e.target.value); })} title="Giây" />
                        {st.confidence > 0 && st.confidence < 0.6 && <div className="tiny warn-text">Độ tin cậy thấp</div>}
                      </td>
                      <td className="imgs">
                        {st.keyframes.map((k) => (
                          <div key={k} className="kf">
                            <img src={frameUrl(vid, k, true)} loading="lazy" alt=""
                                 onClick={(e) => { e.stopPropagation(); onZoom(frameUrl(vid, k), `Bước ${st.no} · ${k}`); }} />
                            <button className="x" title="Bỏ ảnh" onClick={(e) => { e.stopPropagation(); upd(si, i, (x) => { x.keyframes = x.keyframes.filter((y) => y !== k); }); }}>×</button>
                          </div>
                        ))}
                        {!st.keyframes.length && <span className="tiny mute">Chọn bước rồi gán ảnh ở tab Khung hình</span>}
                      </td>
                      <td className="act">
                        <AutoText value={st.action.vi} placeholder="Hành động (tiếng Việt)" onChange={(v) => upd(si, i, (x) => { x.action.vi = v; })} />
                        <AutoText className="en" value={st.action.en} placeholder="Action (English)" onChange={(v) => upd(si, i, (x) => { x.action.en = v; })} />
                        {(st.evidence.speech || st.evidence.screen) && (
                          <details className="evidence" onClick={(e) => e.stopPropagation()}>
                            <summary>Nguồn đối chiếu</summary>
                            {st.evidence.speech && <div><b>🗣 Lời nói:</b> {st.evidence.speech}</div>}
                            {st.evidence.screen && <div><b>🖥 Màn hình:</b> {st.evidence.screen}</div>}
                            {st.evidence.action && <div><b>✋ Thao tác:</b> {st.evidence.action}</div>}
                          </details>
                        )}
                      </td>
                      <td className="checks">
                        <label className="tiny mute">Chữ trên màn hình</label>
                        <LinesEdit value={st.checks.screen_text} placeholder="mỗi dòng 1 mục"
                                   onChange={(v) => upd(si, i, (x) => { x.checks.screen_text = v; })} />
                        <label className="tiny mute">Thông số (tên: giá trị đơn vị)</label>
                        <LinesEdit value={st.checks.parameters.map(paramToLine)} placeholder="VD: Pressure: 5.2E-3 Torr"
                                   onChange={(v) => upd(si, i, (x) => { x.checks.parameters = v.map(lineToParam); })} />
                        <label className="tiny mute">Đèn báo (tên | màu | trạng thái)</label>
                        <LinesEdit value={st.checks.indicators.map(indToLine)} placeholder="VD: READY | green | on"
                                   onChange={(v) => upd(si, i, (x) => { x.checks.indicators = v.map(lineToInd); })} />
                      </td>
                      <td className="notes">
                        {st.notes.map((n: Note, ni) => (
                          <div key={ni} className={`note n-${n.type}`}>
                            <div className="row">
                              <select value={n.type} onChange={(e) => upd(si, i, (x) => { x.notes[ni].type = e.target.value; })}>
                                {Object.entries(NOTE_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                              </select>
                              <button className="link" onClick={() => upd(si, i, (x) => { x.notes.splice(ni, 1); })}>xoá</button>
                            </div>
                            <AutoText value={n.vi} placeholder="Tiếng Việt" onChange={(v) => upd(si, i, (x) => { x.notes[ni].vi = v; })} />
                            <AutoText className="en" value={n.en} placeholder="English" onChange={(v) => upd(si, i, (x) => { x.notes[ni].en = v; })} />
                          </div>
                        ))}
                        <button className="link" onClick={() => upd(si, i, (x) => { x.notes.push({ type: "warning", en: "", vi: "" }); })}>+ Thêm lưu ý</button>
                      </td>
                      <td className="rowtools">
                        <button className="link" title="Lên" disabled={i === 0} onClick={() => mutate((s) => { const a = s.sections[si].steps; [a[i - 1], a[i]] = [a[i], a[i - 1]]; })}>↑</button>
                        <button className="link" title="Xuống" disabled={i === sec.steps.length - 1} onClick={() => mutate((s) => { const a = s.sections[si].steps; [a[i + 1], a[i]] = [a[i], a[i + 1]]; })}>↓</button>
                        <button className="link" title="Chèn bước sau" onClick={() => mutate((s) => { s.sections[si].steps.splice(i + 1, 0, blank(st.t_start)); })}>＋</button>
                        <button className="link danger" title="Xoá bước" onClick={() => { if (confirm(`Xoá bước ${st.no}?`)) mutate((s) => { s.sections[si].steps.splice(i, 1); }); }}>🗑</button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="row">
            <button className="link" onClick={() => mutate((s) => { s.sections[si].steps.push(blank(current)); })}>+ Thêm bước tại {fmtTime(current)}</button>
            <button className="link danger" onClick={() => { if (confirm("Xoá cả phần này?")) mutate((s) => { s.sections.splice(si, 1); }); }}>Xoá phần</button>
          </div>
        </section>
      ))}
      <button className="ghost" onClick={() => mutate((s) => { s.sections.push({ kind: "shutdown", title: { en: "Shutdown", vi: "Tắt máy" }, steps: [] }); })}>+ Thêm phần (VD: Tắt máy / Standby)</button>
    </div>
  );
}
