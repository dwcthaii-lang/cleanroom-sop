import type { Bi, SOP } from "../types";
import { AutoText } from "./Editable";

function BiField({ label, value, onChange }: { label: string; value: Bi; onChange: (b: Bi) => void }) {
  return (
    <div className="bifield">
      <label>{label}</label>
      <AutoText value={value.vi} placeholder="Tiếng Việt" onChange={(v) => onChange({ ...value, vi: v })} />
      <AutoText className="en" value={value.en} placeholder="English" onChange={(v) => onChange({ ...value, en: v })} />
    </div>
  );
}

function BiList({ label, items, onChange }: { label: string; items: Bi[]; onChange: (b: Bi[]) => void }) {
  return (
    <div className="bilist">
      <label>{label}</label>
      {items.map((it, i) => (
        <div key={i} className="bi-item">
          <AutoText value={it.vi} placeholder="Tiếng Việt" onChange={(v) => onChange(items.map((x, j) => (j === i ? { ...x, vi: v } : x)))} />
          <AutoText className="en" value={it.en} placeholder="English" onChange={(v) => onChange(items.map((x, j) => (j === i ? { ...x, en: v } : x)))} />
          <button className="link danger" onClick={() => onChange(items.filter((_, j) => j !== i))}>xoá</button>
        </div>
      ))}
      <button className="link" onClick={() => onChange([...items, { en: "", vi: "" }])}>+ Thêm</button>
    </div>
  );
}

export default function Overview({ sop, mutate }: { sop: SOP; mutate: (fn: (s: SOP) => void) => void }) {
  const g = sop.general;
  const nSteps = sop.sections.reduce((a, s) => a + s.steps.length, 0);
  return (
    <div className="overview">
      <p className="mute small">{sop.sections.length} phần · {nSteps} bước · {sop.glossary.length} thuật ngữ · {sop.generated_by} · {sop.generated_at}</p>
      <BiField label="Thiết bị / quy trình" value={g.equipment} onChange={(b) => mutate((s) => { s.general.equipment = b; })} />
      <div className="bifield"><label>Model / mã thiết bị</label>
        <AutoText value={g.model} onChange={(v) => mutate((s) => { s.general.model = v; })} /></div>
      <BiField label="Mục đích sử dụng" value={g.purpose} onChange={(b) => mutate((s) => { s.general.purpose = b; })} />
      <BiField label="Tóm tắt tổng quan" value={g.summary} onChange={(b) => mutate((s) => { s.general.summary = b; })} />
      <h3>An toàn trước khi vận hành</h3>
      <BiList label="PPE (đồ bảo hộ)" items={g.safety.ppe} onChange={(b) => mutate((s) => { s.general.safety.ppe = b; })} />
      <BiList label="Điều kiện tiên quyết" items={g.safety.prerequisites} onChange={(b) => mutate((s) => { s.general.safety.prerequisites = b; })} />
      <BiList label="Cảnh báo bắt buộc" items={g.safety.mandatory_warnings}
              onChange={(b) => mutate((s) => { s.general.safety.mandatory_warnings = b.map((x) => ({ type: "warning", ...x })); })} />
      <h3>Điểm cần xác nhận với kỹ sư phụ trách</h3>
      <BiList label="" items={sop.open_questions} onChange={(b) => mutate((s) => { s.open_questions = b; })} />
    </div>
  );
}
