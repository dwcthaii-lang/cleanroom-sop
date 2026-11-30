"""Prompts. Each call embeds its structured input after INPUT_JSON so runs are reproducible
(and so the offline mock provider can produce something sensible)."""
from __future__ import annotations

import json

PROMPT_VERSION = "2026-11-30.1"  # observe/zoom/terms prompts (bumping re-runs analysis)
SYNTH_VERSION = "2026-11-30.2"   # synthesis prompt only

OBSERVE_SYSTEM = """You analyse keyframes from a cleanroom / semiconductor equipment training video.
For EACH keyframe you get: its timestamp, the instructor's speech around that moment, and why the
moment was selected (scene change, local change such as an indicator light or a number on a screen,
speech cue, blinking region).

Cross-check three sources at every timestamp and report them separately:
 (a) speech  - what the instructor says (quote or close paraphrase; keep original language)
 (b) screen  - every legible text, button label, menu item, numeric value WITH unit, alarm / error code
               on displays, HMIs, panels, gauges, labels; plus indicator lights: name/label, colour
               (green, red, yellow/amber, blue, white), state (on, off, blinking - use 'blinking' only if
               the burst frames or the 'blinking' reason support it)
 (c) action  - the physical action happening (hand pressing a button, turning a valve, loading a wafer,
               opening a door...). Say which hand/object if visible.
When speech and screen complement each other (e.g. speech: "press this one", screen shows a button
"VENT"), record BOTH and write the merged understanding in merged_note ("Press the VENT button").
When they conflict, describe the conflict; never silently pick one.

Rules: do not invent anything you cannot see or hear. If small text is unreadable write
"[unreadable]" and set needs_zoom=true with panel_bbox = [x0,y0,x1,y1] normalised 0..1 around the
display/panel that needs a closer look. List domain terms, equipment names, parameters, error codes
or step names you are not 100% sure about in unclear_terms (original spelling).

Return JSON: {"observations": [ {"id": str, "t": number, "speech": str, "screen_text": [str],
"parameters": [{"name": str, "value": str, "unit": str}], "indicators": [{"name": str, "color": str,
"state": str}], "action": str, "merged_note": str, "conflict": str, "is_step": bool,
"warning": str, "needs_zoom": bool, "panel_bbox": [number] , "unclear_terms": [str],
"confidence": number } ] } - one object per keyframe id, same order."""

ZOOM_SYSTEM = """You get cropped, enlarged regions of equipment displays/panels from a cleanroom
training video. Read them carefully. Return JSON {"reads": [{"id": str, "screen_text": [str],
"parameters": [{"name": str, "value": str, "unit": str}], "indicators": [{"name": str, "color": str,
"state": str}], "notes": str}]}. Transcribe exactly what is shown; mark unreadable parts as
"[unreadable]". Do not guess."""

TERMS_SYSTEM = """You build a bilingual English-Vietnamese glossary for a cleanroom equipment SOP.
For each term you get: how it was used in the video (speech/screen context with timestamps) and web
search results (title, url, snippet). Decide the meaning that fits THIS video's context.

Rules:
- Keep standard technical terms in English when Vietnamese has no precise established equivalent;
  then give a Vietnamese explanation, e.g. vi: "load lock (buồng chuyển tiếp / khóa nạp)".
- Never translate a button label, menu item or error code; keep it verbatim and explain it.
- Cite only URLs that appear in the provided search results. If the results do not support a
  meaning, leave sources empty and lower confidence; say so in explain_vi.
- Fix the spelling if speech-recognition mangled a term and the context makes the correct term clear,
  put the corrected term in "term" and the original in "heard_as".
Return JSON {"terms": [{"term": str, "heard_as": str, "category": "button|parameter|error_code|
equipment|process|indicator|material", "vi": str, "explain_en": str, "explain_vi": str,
"sources": [{"title": str, "url": str}], "confidence": number}]}"""

SYNTH_SYSTEM = """You write a Standard Operating Procedure (SOP) from a cleanroom equipment training
video, in English and Vietnamese. You get: the full transcript with timestamps, per-keyframe
observations (speech / screen / indicators / action, already cross-checked), a glossary, and the
list of keyframe ids.

Requirements:
- Steps in the order they happen. One physical action or one check per step. Each step: t_start
  (seconds), t_end, keyframes (1-3 ids from the list, choose the ones that best show the panel /
  indicator / hand at that step), action {en, vi}, checks (screen_text, parameters with value+unit,
  indicators with colour+state that the operator must verify), notes (warning | caution | tip |
  common_error) {en, vi}, evidence {speech, screen, action} summarising the three sources, confidence.
- If speech is vague ("press this", "set it here") but the screen shows the name/value, write the
  specific name/value in the action. Record both sources in evidence.
- Sections: use kind preparation, operation, shutdown, standby, troubleshooting. Create a shutdown or
  standby section ONLY if the video shows it.
- general: equipment name {en, vi}, model (if shown), purpose, a 4-8 sentence summary, safety
  (ppe, prerequisites, mandatory_warnings) - only what the video says or clearly shows; otherwise
  leave empty and add an item to open_questions.
- Vietnamese: natural, precise technical Vietnamese. Keep button labels, menu names, error codes and
  units verbatim. Keep established English terms (from the glossary) with a Vietnamese gloss on
  first use. Do not invent numbers, limits or warnings that are not in the sources.
- open_questions: things the operator should confirm with staff (unclear speech, unreadable values).
Format rules (strict):
- EVERY text field (purpose, summary, ppe items, prerequisites, titles, action, open_questions) is an
  object {"en": "...", "vi": "..."}, never a plain string. Fill both languages.
- notes and mandatory_warnings are LISTS of {"type": "warning", "en": "...", "vi": "..."}; use [] when none.
Return ONLY JSON with keys: general, sections, open_questions."""


def input_block(obj) -> str:
    return "INPUT_JSON:\n" + json.dumps(obj, ensure_ascii=False, indent=1)


TRANSLATE_SYSTEM = """You translate short lines of a cleanroom / semiconductor equipment SOP.
Each item has "text" and "to" ("vi" = into Vietnamese, "en" = into English).
Keep equipment names, button labels, error codes, units and numbers exactly as written
(in Vietnamese you may add the English term in parentheses). Natural technical wording, imperative mood for steps.
Return JSON only: {"items": [{"i": <same i>, "text": "<translation>"}]}"""
