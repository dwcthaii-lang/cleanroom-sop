export type Bi = { en: string; vi: string };
export type Param = { name: string; value: string; unit: string };
export type Indicator = { name: string; color: string; state: string };
export type Note = { type: string; en: string; vi: string };
export type Step = {
  no: number; t_start: number; t_end?: number | null; keyframes: string[]; action: Bi;
  checks: { screen_text: string[]; parameters: Param[]; indicators: Indicator[] };
  notes: Note[]; evidence: { speech: string; screen: string; action: string };
  confidence: number; edited: boolean;
};
export type Section = { kind: string; title: Bi; steps: Step[] };
export type GlossaryEntry = {
  term: string; heard_as?: string; category: string; vi: string; explain_en: string; explain_vi: string;
  context_t: number[]; sources: { title: string; url: string }[]; confidence: number;
};
export type SOP = {
  schema_version: string;
  video: { id: string; file: string; duration_s: number; language: string };
  general: {
    equipment: Bi; model: string; purpose: Bi; summary: Bi;
    safety: { ppe: Bi[]; prerequisites: Bi[]; mandatory_warnings: Note[] };
  };
  glossary: GlossaryEntry[]; sections: Section[]; open_questions: Bi[];
  generated_by: string; generated_at: string;
};
export type Video = {
  id: string; path: string; name: string; size: number; duration: number | null; status: string;
  stage: string; progress: number; message: string; error: string; exists?: boolean; has_sop?: boolean;
};
export type VideoDetail = Video & {
  stages: Record<string, string>; stage_labels: Record<string, string>; log: string[];
  meta: { width: number; height: number; fps: number } | null; has_edits: boolean;
};
export type Keyframe = {
  id: string; t: number; file: string; sources: string[]; reasons: string[]; blink: boolean; burst: string[];
};
export type Observation = {
  id: string; t: number; speech?: string; screen_text?: string[]; parameters?: Param[];
  indicators?: Indicator[]; action?: string; merged_note?: string; conflict?: string; warning?: string;
  unclear_terms?: string[]; confidence?: number;
};
export type Segment = { start: number; end: number; text: string };
