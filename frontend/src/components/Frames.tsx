import { fmtTime, frameUrl } from "../api";
import type { Keyframe, Observation } from "../types";

const SRC: Record<string, string> = { scene: "chuyển cảnh", local: "thay đổi cục bộ", speech: "lời nói", blink: "nhấp nháy", fallback: "định kỳ", start: "đầu video" };

export default function Frames({ vid, keyframes, obs, onSeek, onZoom, onAssign, selectedLabel }: {
  vid: string; keyframes: Keyframe[]; obs: Record<string, Observation>; onSeek: (t: number) => void;
  onZoom: (src: string, cap: string) => void; onAssign: ((id: string) => void) | null; selectedLabel: string;
}) {
  if (!keyframes.length) return <p className="mute">Chưa có khung hình.</p>;
  return (
    <div>
      <p className="small mute">{keyframes.length} khung hình chính. {onAssign ? `Bấm "Gán" để thêm ảnh vào ${selectedLabel}.` : "Chọn một bước ở tab SOP để gán ảnh."}</p>
      <div className="frames">
        {keyframes.map((k) => {
          const o = obs[k.id];
          return (
            <div key={k.id} className="frame card">
              <img src={frameUrl(vid, k.file, true)} loading="lazy" alt="" onClick={() => onZoom(frameUrl(vid, k.file), `${fmtTime(k.t)} · ${k.id}`)} />
              <div className="row">
                <button className="ts" onClick={() => onSeek(k.t)}>▶ {fmtTime(k.t)}</button>
                {onAssign && <button className="link" onClick={() => onAssign(k.id)}>Gán</button>}
              </div>
              <div className="tags">{k.sources.map((s) => <span key={s} className={`tag t-${s}`}>{SRC[s] || s}</span>)}</div>
              {o && (
                <div className="obs small">
                  {o.speech && <div>🗣 {o.speech}</div>}
                  {!!o.screen_text?.length && <div>🖥 {o.screen_text.join(" · ")}</div>}
                  {!!o.parameters?.length && <div>📏 {o.parameters.map((p) => `${p.name}: ${p.value} ${p.unit}`).join(" · ")}</div>}
                  {!!o.indicators?.length && <div>💡 {o.indicators.map((i) => `${i.name} ${i.color} ${i.state}`).join(" · ")}</div>}
                  {o.action && <div>✋ {o.action}</div>}
                  {o.conflict && <div className="warn-text">≠ {o.conflict}</div>}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
