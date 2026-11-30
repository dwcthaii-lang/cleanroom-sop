import { useEffect, useRef } from "react";
import { fmtTime } from "../api";
import type { Segment } from "../types";

export default function Transcript({ segments, current, onSeek, language }: { segments: Segment[]; current: number; onSeek: (t: number) => void; language?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const idx = segments.findIndex((s) => current >= s.start && current < s.end + 0.3);
  useEffect(() => {
    const el = box.current?.querySelector(".seg.active") as HTMLElement | null;
    el?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [idx]);
  if (!segments.length) return <p className="mute">Chưa có transcript (video chưa xử lý, hoặc không có lời nói).</p>;
  return (
    <div ref={box} className="transcript">
      {language && <p className="tiny mute">Ngôn ngữ nhận dạng: {language}</p>}
      {segments.map((s, i) => (
        <div key={i} className={`seg ${i === idx ? "active" : ""}`} onClick={() => onSeek(s.start)}>
          <span className="ts">{fmtTime(s.start)}</span> {s.text}
        </div>
      ))}
    </div>
  );
}
