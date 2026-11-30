import { useLayoutEffect, useRef } from "react";

/** Auto-growing textarea used for every editable cell. */
export function AutoText({ value, onChange, placeholder, className = "" }: {
  value: string; onChange: (v: string) => void; placeholder?: string; className?: string;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (el) { el.style.height = "auto"; el.style.height = el.scrollHeight + 2 + "px"; }
  }, [value]);
  return (
    <textarea ref={ref} rows={1} className={`edit ${className}`} value={value ?? ""} placeholder={placeholder}
              onChange={(e) => onChange(e.target.value)} />
  );
}

/** Edit a list of strings as lines. */
export function LinesEdit({ value, onChange, placeholder }: {
  value: string[]; onChange: (v: string[]) => void; placeholder?: string;
}) {
  return <AutoText value={(value || []).join("\n")} placeholder={placeholder}
                   onChange={(v) => onChange(v.split("\n"))} />;
}

export function cleanLines(v: string[]) { return v.map((x) => x.trim()).filter(Boolean); }
