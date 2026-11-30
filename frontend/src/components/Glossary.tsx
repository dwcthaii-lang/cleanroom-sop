import { fmtTime } from "../api";
import type { SOP } from "../types";
import { AutoText } from "./Editable";

export default function Glossary({ sop, mutate, onSeek }: { sop: SOP; mutate: (fn: (s: SOP) => void) => void; onSeek: (t: number) => void }) {
  return (
    <div className="tablewrap">
      <table className="gloss">
        <thead><tr><th>Thuật ngữ</th><th>Tiếng Việt</th><th>Giải thích</th><th>Xuất hiện</th><th>Nguồn</th><th /></tr></thead>
        <tbody>
          {sop.glossary.map((g, i) => (
            <tr key={i}>
              <td>
                <AutoText className="strong" value={g.term} onChange={(v) => mutate((s) => { s.glossary[i].term = v; })} />
                <div className="tiny mute">{g.category}{g.heard_as && g.heard_as !== g.term ? ` · nghe thành "${g.heard_as}"` : ""}</div>
                {g.confidence > 0 && g.confidence < 0.5 && <div className="tiny warn-text">Chưa chắc chắn</div>}
              </td>
              <td><AutoText value={g.vi} onChange={(v) => mutate((s) => { s.glossary[i].vi = v; })} /></td>
              <td>
                <AutoText value={g.explain_vi} placeholder="Giải thích (VI)" onChange={(v) => mutate((s) => { s.glossary[i].explain_vi = v; })} />
                <AutoText className="en" value={g.explain_en} placeholder="Explanation (EN)" onChange={(v) => mutate((s) => { s.glossary[i].explain_en = v; })} />
              </td>
              <td className="times">{(g.context_t || []).slice(0, 5).map((t) => <button key={t} className="ts small" onClick={() => onSeek(t)}>{fmtTime(t)}</button>)}</td>
              <td className="srcs">
                {g.sources?.length ? g.sources.map((s) => <div key={s.url}><a href={s.url} target="_blank" rel="noreferrer">{(s.title || s.url).slice(0, 60)}</a></div>)
                  : <span className="mute tiny">[cần bổ sung]</span>}
              </td>
              <td><button className="link danger" onClick={() => mutate((s) => { s.glossary.splice(i, 1); })}>🗑</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <button className="link" onClick={() => mutate((s) => { s.glossary.push({ term: "", category: "process", vi: "", explain_en: "", explain_vi: "", context_t: [], sources: [], confidence: 1 }); })}>+ Thêm thuật ngữ</button>
    </div>
  );
}
