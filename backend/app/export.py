"""Export SOP to Markdown (zip with images), self-contained HTML (images embedded), JSON."""
from __future__ import annotations

import base64
import html
import io
import json
import zipfile
from pathlib import Path

import cv2

from .pipeline import media

NOTE_LABEL = {"warning": ("⚠️", "Cảnh báo / Warning"), "caution": ("⚠️", "Thận trọng / Caution"),
              "tip": ("💡", "Mẹo / Tip"), "common_error": ("❌", "Lỗi thường gặp / Common error"),
              "note": ("📝", "Lưu ý / Note")}
KIND_LABEL = {"preparation": "Chuẩn bị / Preparation", "operation": "Vận hành / Operation",
              "shutdown": "Tắt máy / Shutdown", "standby": "Trạng thái chờ / Standby",
              "troubleshooting": "Xử lý sự cố / Troubleshooting"}


def ts(t) -> str:
    try:
        t = float(t)
    except (TypeError, ValueError):
        return "--:--"
    m, s = divmod(int(round(t)), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _img_bytes(path: Path, max_w: int = 1280, q: int = 82) -> bytes | None:
    img = media.imread(path)
    if img is None:
        return None
    h, w = img.shape[:2]
    if w > max_w:
        img = cv2.resize(img, (max_w, int(h * max_w / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
    return buf.tobytes() if ok else None


def _bi(b: dict | None) -> tuple[str, str]:
    b = b or {}
    return b.get("en", "") or "", b.get("vi", "") or ""


def _indicator(i: dict) -> str:
    return " ".join(x for x in [i.get("name", ""), f"({i.get('color', '')}, {i.get('state', '')})".replace("(, )", "")] if x).strip()


def _param(p: dict) -> str:
    return f"{p.get('name', '')}: {p.get('value', '')} {p.get('unit', '')}".strip()


def _one(x) -> str:
    return " ".join(str(x or "").split())


def _span(st: dict, next_start=None) -> str:
    """'mm:ss – mm:ss'; without t_end the step runs until the next step starts."""
    a, b = st.get("t_start"), st.get("t_end")
    if b in (None, "") or float(b or 0) <= float(a or 0):
        b = next_start
    return f"{ts(a)} – {ts(b)}" if b is not None and float(b) > float(a or 0) else ts(a)


def to_markdown(sop: dict, image_prefix: str = "images/", img_src=None, detail: bool = False) -> str:
    """img_src(keyframe_id) -> url/data-uri overrides image_prefix. detail=True adds evidence + confidence."""
    g = sop.get("general", {})
    eq_en, eq_vi = _bi(g.get("equipment"))
    L = [f"# SOP: {eq_vi or eq_en or sop.get('video', {}).get('file', '')}", ""]
    if eq_en and eq_vi and eq_en != eq_vi:
        L += [f"*{eq_en}*", ""]
    v = sop.get("video", {})
    L += [f"- Video: `{v.get('file', '')}` ({ts(v.get('duration_s'))})", f"- Model: {g.get('model') or '—'}",
          f"- Tạo bởi: {sop.get('generated_by', '')} · {sop.get('generated_at', '')}", ""]
    pen, pvi = _bi(g.get("purpose"))
    sen, svi = _bi(g.get("summary"))
    L += ["## 1. Thông tin chung / General", ""]
    if pvi or pen:
        L += [f"**Mục đích:** {pvi}", "", f"**Purpose:** {pen}", ""]
    if svi or sen:
        L += [f"**Tóm tắt:** {svi}", "", f"**Summary:** {sen}", ""]
    saf = g.get("safety", {})
    L += ["### An toàn / Safety", ""]
    for label, key in (("PPE", "ppe"), ("Điều kiện trước khi vận hành / Prerequisites", "prerequisites")):
        items = saf.get(key) or []
        if items:
            L.append(f"**{label}:**")
            L += [f"- {x.get('vi', '')}  \n  *{x.get('en', '')}*" for x in items]
            L.append("")
    for w in saf.get("mandatory_warnings") or []:
        L += [f"> ⚠️ **{w.get('vi', '')}**  \n> *{w.get('en', '')}*", ""]
    if not any(saf.get(k) for k in ("ppe", "prerequisites", "mandatory_warnings")):
        L += ["_Video không nêu yêu cầu an toàn. Hãy xác nhận với quản lý phòng sạch._", ""]

    gl = sop.get("glossary") or []
    L += ["## 2. Thuật ngữ / Glossary", ""]
    if gl:
        L += ["| Thuật ngữ | Loại | Tiếng Việt | Giải thích | Nguồn |", "|---|---|---|---|---|"]
        for e in gl:
            src = "; ".join(f"[{(s.get('title') or s.get('url'))[:40]}]({s.get('url')})" for s in e.get("sources") or [])
            cell = lambda x: str(x or "").replace("|", "\\|").replace("\n", " ")  # noqa: E731
            L.append(f"| **{cell(e.get('term'))}** | {cell(e.get('category'))} | {cell(e.get('vi'))} | "
                     f"{cell(e.get('explain_vi'))}<br>*{cell(e.get('explain_en'))}* | {src or '[cần bổ sung]'} |")
        L.append("")
    sec_no = 3
    flat = [st for sec in sop.get("sections") or [] for st in sec.get("steps") or []]
    next_start = {id(st): (flat[i + 1].get("t_start") if i + 1 < len(flat) else sop.get("video", {}).get("duration_s"))
                  for i, st in enumerate(flat)}
    for sec in sop.get("sections") or []:
        ten, tvi = _bi(sec.get("title"))
        L += [f"## {sec_no}. {tvi or KIND_LABEL.get(sec.get('kind'), sec.get('kind'))}" + (f" / {ten}" if ten else ""), ""]
        sec_no += 1
        for st in sec.get("steps") or []:
            aen, avi = (_one(x) for x in _bi(st.get("action")))
            L += [f"### Bước {st.get('no')} · [{_span(st, next_start.get(id(st))) if detail else ts(st.get('t_start'))}]", "",
                  f"**{avi}**  ", f"*{aen}*", ""]
            for kf in st.get("keyframes") or []:
                src = img_src(kf) if img_src else f"{image_prefix}{kf}"
                if src:
                    L += [f"![Bước {st.get('no')} – {ts(st.get('t_start'))}]({src})", ""]
            ch = st.get("checks") or {}
            rows = [("Màn hình", "; ".join(ch.get("screen_text") or [])),
                    ("Thông số", "; ".join(_param(p) for p in ch.get("parameters") or [])),
                    ("Đèn báo", "; ".join(_indicator(i) for i in ch.get("indicators") or []))]
            for k, val in rows:
                if val:
                    L.append(f"- **{k}:** {val}")
            for n in st.get("notes") or []:
                icon, lab = NOTE_LABEL.get(n.get("type"), NOTE_LABEL["note"])
                L.append(f"- {icon} **{lab}:** {n.get('vi', '')} — *{n.get('en', '')}*")
            if detail:
                ev = st.get("evidence") or {}
                for k, lab in (("speech", "Lời nói"), ("screen", "Màn hình/đèn"), ("action", "Thao tác")):
                    if ev.get(k):
                        L.append(f"- 🔎 *{lab}:* {_one(ev[k])}")
                if st.get("confidence"):
                    L.append(f"- Độ tin cậy: {float(st['confidence']):.0%}" + (" · đã sửa tay" if st.get("edited") else ""))
            L.append("")
    oq = sop.get("open_questions") or []
    if oq:
        L += [f"## {sec_no}. Điểm cần xác nhận / Open questions", ""] + [f"- {q.get('vi', '')} — *{q.get('en', '')}*" for q in oq] + [""]
    return "\n".join(L)


def full_markdown(sop: dict, kf_dir: Path, transcript: dict | None = None,
                  keyframes: list | None = None, observations: list | None = None, embed_images: bool = True) -> str:
    """One self-contained .md: SOP with time range per step, evidence, images embedded as data URIs,
    plus appendices: full transcript and per-keyframe 3-source observations, all with timestamps."""
    cache: dict[str, str | None] = {}

    def src(k: str):
        if k not in cache:
            data = _img_bytes(kf_dir / k, 960, 75) if embed_images else None
            cache[k] = ("data:image/jpeg;base64," + base64.b64encode(data).decode()) if data else None
        return cache[k]

    L = [to_markdown(sop, img_src=src, detail=True).rstrip(), ""]
    cell = lambda x: str(x or "").replace("|", "\\|").replace("\n", " ").strip()  # noqa: E731
    obs = {o.get("id"): o for o in observations or [] if isinstance(o, dict)}
    if keyframes:
        L += ["## Phụ lục A. Khung hình & quan sát 3 nguồn / Keyframes & 3-source observations", "",
              "| Thời điểm | Khung | Lý do chọn | Lời nói | Màn hình / đèn | Thao tác | Ghi chú |",
              "|---|---|---|---|---|---|---|"]
        for k in sorted(keyframes, key=lambda x: float(x.get("t") or 0)):
            o = obs.get(k.get("id"), {})
            screen = "; ".join([*(o.get("screen_text") or []),
                                *(_param(p) for p in o.get("parameters") or [] if isinstance(p, dict)),
                                *(_indicator(i) for i in o.get("indicators") or [] if isinstance(i, dict))])
            note = "; ".join(x for x in (o.get("merged_note"), ("⚠️ " + o["conflict"]) if o.get("conflict") else "") if x)
            L.append(f"| {ts(k.get('t'))} | {cell(k.get('id'))} | {cell(', '.join(k.get('reasons') or []))} | "
                     f"{cell(o.get('speech'))} | {cell(screen)} | {cell(o.get('action'))} | {cell(note)} |")
        L.append("")
    segs = (transcript or {}).get("segments") or []
    if segs:
        lang = (transcript or {}).get("language") or ""
        L += [f"## Phụ lục B. Lời thoại đầy đủ / Full transcript" + (f" ({lang})" if lang else ""), ""]
        L += [f"- **[{ts(sg.get('start'))} – {ts(sg.get('end'))}]** {str(sg.get('text', '')).strip()}" for sg in segs]
        L.append("")
    return "\n".join(L)


def markdown_zip(sop: dict, kf_dir: Path) -> bytes:
    buf = io.BytesIO()
    used = sorted({k for sec in sop.get("sections", []) for st in sec.get("steps", []) for k in st.get("keyframes", [])})
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("sop.md", to_markdown(sop))
        z.writestr("sop.json", json.dumps(sop, ensure_ascii=False, indent=1))
        for k in used:
            data = _img_bytes(kf_dir / k, 1920, 88)
            if data:
                z.writestr(f"images/{k}", data)
    return buf.getvalue()


CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#1b1f24;--mute:#5b6570;--line:#dde2e8;--acc:#0b6bcb;--warn:#b54708;--warnbg:#fff4e5;--err:#b42318;--errbg:#fdecea;--ok:#067647}
@media (prefers-color-scheme:dark){:root{--bg:#121417;--card:#1b1e23;--ink:#e8eaed;--mute:#9aa4af;--line:#2d333b;--acc:#5aa9ff;--warn:#f5b45b;--warnbg:#2e2414;--err:#ff8a80;--errbg:#2f1a1a;--ok:#5bd69a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:980px;margin:0 auto;padding:16px}h1{font-size:1.6rem;margin:.2em 0}h2{font-size:1.25rem;margin:1.6em 0 .6em;padding-bottom:.3em;border-bottom:2px solid var(--line)}
.en{color:var(--mute);font-style:italic}.meta{color:var(--mute);font-size:.9rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:12px 0}
.warn{background:var(--warnbg);border-left:4px solid var(--warn);padding:8px 12px;border-radius:8px;margin:6px 0}
.err{background:var(--errbg);border-left:4px solid var(--err);padding:8px 12px;border-radius:8px;margin:6px 0}
.step{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:14px}
.step img{width:100%;border-radius:8px;border:1px solid var(--line);cursor:zoom-in}
.no{display:inline-flex;align-items:center;justify-content:center;min-width:2em;height:2em;border-radius:1em;background:var(--acc);color:#fff;font-weight:700;margin-right:.5em}
.t{font-family:ui-monospace,Consolas,monospace;color:var(--acc);font-size:.95rem}
.act{font-weight:650;font-size:1.05rem}.kv{margin:.4em 0;font-size:.95rem}.kv b{color:var(--mute);font-weight:600}
table{width:100%;border-collapse:collapse;font-size:.92rem}th,td{border:1px solid var(--line);padding:6px 8px;vertical-align:top;text-align:left}th{background:var(--card)}
.tablewrap{overflow-x:auto}a{color:var(--acc)}
dialog{padding:0;border:0;background:transparent;max-width:98vw}dialog img{max-width:98vw;max-height:94vh}dialog::backdrop{background:rgba(0,0,0,.85)}
nav.toc a{display:inline-block;margin:2px 10px 2px 0}
@media (max-width:720px){.step{grid-template-columns:1fr}main{padding:12px}table.g,table.g tbody,table.g tr,table.g td{display:block;width:100%}table.g tr:first-child{display:none}table.g tr{border-bottom:2px solid var(--line);padding:6px 0}table.g td{border:0;padding:2px 0}}
@media print{body{background:#fff;color:#000}.card{break-inside:avoid;border-color:#bbb}nav.toc,dialog{display:none}main{max-width:none}.step{grid-template-columns:1fr 1fr}}
"""


def to_html(sop: dict, kf_dir: Path) -> str:
    e = html.escape
    cache: dict[str, str] = {}

    def img(k: str) -> str:
        if k not in cache:
            data = _img_bytes(kf_dir / k)
            cache[k] = "data:image/jpeg;base64," + base64.b64encode(data).decode() if data else ""
        return cache[k]

    g = sop.get("general", {})
    eq_en, eq_vi = _bi(g.get("equipment"))
    title = eq_vi or eq_en or sop.get("video", {}).get("file", "SOP")
    P = [f"<!doctype html><html lang='vi'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>SOP – {e(title)}</title><style>{CSS}</style></head><body><main>"]
    P.append(f"<h1>SOP: {e(title)}</h1>")
    if eq_en and eq_en != eq_vi:
        P.append(f"<div class='en'>{e(eq_en)}</div>")
    v = sop.get("video", {})
    P.append(f"<div class='meta'>Video: {e(v.get('file', ''))} · {ts(v.get('duration_s'))} · Model: {e(g.get('model') or '—')} · "
             f"{e(sop.get('generated_at', ''))}</div>")
    secs = sop.get("sections") or []
    P.append("<nav class='toc card'><b>Mục lục:</b> <a href='#general'>Thông tin chung</a><a href='#glossary'>Thuật ngữ</a>" +
             "".join(f"<a href='#sec{i}'>{e(_bi(s.get('title'))[1] or KIND_LABEL.get(s.get('kind'), ''))}</a>" for i, s in enumerate(secs)) +
             "</nav>")
    P.append("<h2 id='general'>Thông tin chung / General</h2><div class='card'>")
    for lab, key in (("Mục đích / Purpose", "purpose"), ("Tóm tắt / Summary", "summary")):
        en, vi = _bi(g.get(key))
        if en or vi:
            P.append(f"<p><b>{lab}:</b> {e(vi)}<br><span class='en'>{e(en)}</span></p>")
    saf = g.get("safety", {})
    for lab, key in (("PPE", "ppe"), ("Điều kiện trước khi vận hành / Prerequisites", "prerequisites")):
        items = saf.get(key) or []
        if items:
            P.append(f"<p><b>{lab}:</b></p><ul>" + "".join(f"<li>{e(x.get('vi', ''))}<br><span class='en'>{e(x.get('en', ''))}</span></li>" for x in items) + "</ul>")
    for w in saf.get("mandatory_warnings") or []:
        P.append(f"<div class='warn'>⚠️ <b>{e(w.get('vi', ''))}</b><br><span class='en'>{e(w.get('en', ''))}</span></div>")
    if not any(saf.get(k) for k in ("ppe", "prerequisites", "mandatory_warnings")):
        P.append("<p class='meta'>Video không nêu yêu cầu an toàn. Hãy xác nhận với quản lý phòng sạch.</p>")
    P.append("</div>")
    P.append("<h2 id='glossary'>Thuật ngữ / Glossary</h2><div class='tablewrap'><table class='g'><tr><th>Thuật ngữ</th><th>Tiếng Việt</th><th>Giải thích</th><th>Nguồn</th></tr>")
    for x in sop.get("glossary") or []:
        src = "<br>".join(f"<a href='{e(s.get('url', ''))}' target='_blank' rel='noopener'>{e((s.get('title') or s.get('url', ''))[:60])}</a>"
                          for s in x.get("sources") or []) or "<span class='meta'>[cần bổ sung]</span>"
        P.append(f"<tr><td><b>{e(x.get('term', ''))}</b><div class='meta'>{e(x.get('category', ''))}</div></td><td>{e(x.get('vi', ''))}</td>"
                 f"<td>{e(x.get('explain_vi', ''))}<br><span class='en'>{e(x.get('explain_en', ''))}</span></td><td>{src}</td></tr>")
    P.append("</table></div>")
    for i, sec in enumerate(secs):
        ten, tvi = _bi(sec.get("title"))
        P.append(f"<h2 id='sec{i}'>{e(tvi or KIND_LABEL.get(sec.get('kind'), ''))}" + (f" <span class='en'>/ {e(ten)}</span>" if ten else "") + "</h2>")
        for st in sec.get("steps") or []:
            aen, avi = _bi(st.get("action"))
            imgs = "".join(f"<img loading='lazy' src='{img(k)}' alt='Bước {st.get('no')}' onclick='zoom(this)'>" for k in st.get("keyframes") or [] if img(k))
            ch = st.get("checks") or {}
            kv = []
            if ch.get("screen_text"):
                kv.append(("Màn hình", "; ".join(ch["screen_text"])))
            if ch.get("parameters"):
                kv.append(("Thông số", "; ".join(_param(p) for p in ch["parameters"])))
            if ch.get("indicators"):
                kv.append(("Đèn báo", "; ".join(_indicator(i) for i in ch["indicators"])))
            notes = "".join(
                f"<div class='{'err' if n.get('type') == 'common_error' else 'warn'}'>{NOTE_LABEL.get(n.get('type'), NOTE_LABEL['note'])[0]} "
                f"<b>{e(n.get('vi', ''))}</b><br><span class='en'>{e(n.get('en', ''))}</span></div>" for n in st.get("notes") or [])
            P.append(
                f"<div class='card step'><div>{imgs}</div><div><div><span class='no'>{st.get('no')}</span><span class='t'>{ts(st.get('t_start'))}</span></div>"
                f"<p class='act'>{e(avi)}</p><p class='en'>{e(aen)}</p>" +
                "".join(f"<div class='kv'><b>{k}:</b> {e(val)}</div>" for k, val in kv) + notes + "</div></div>")
    oq = sop.get("open_questions") or []
    if oq:
        P.append("<h2>Điểm cần xác nhận / Open questions</h2><ul>" + "".join(f"<li>{e(q.get('vi', ''))}<br><span class='en'>{e(q.get('en', ''))}</span></li>" for q in oq) + "</ul>")
    P.append("<dialog id='dlg' onclick='this.close()'><img id='dlgimg' alt=''></dialog>"
             "<script>function zoom(i){const d=document.getElementById('dlg');document.getElementById('dlgimg').src=i.src;d.showModal()}</script>")
    P.append("</main></body></html>")
    return "".join(P)
