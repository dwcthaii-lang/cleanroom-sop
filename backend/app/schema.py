"""SOP JSON schema (pydantic). Lenient on input so imperfect model output still validates."""
from __future__ import annotations

from typing import ClassVar, Literal, Optional

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "1.0"


_VI = re.compile(r"[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]")
NOTE_TYPES = ("warning", "caution", "tip", "common_error", "note")


def _text_to_bi(v: str) -> dict:
    """A bare string where {en, vi} was expected: put it on the side its language belongs to."""
    return {"en": "", "vi": v} if _VI.search(v) else {"en": v, "vi": ""}


def _as_list(v):
    """Models sometimes return one object, a string, null or {key: item} where a list is expected."""
    if v is None or v == "":
        return []
    if isinstance(v, (list, tuple)):
        return list(v)
    if isinstance(v, dict):
        # {"warning": {...}, "tip": {...}} -> [{"type": "warning", ...}, ...]
        if v and all(k in NOTE_TYPES for k in v):
            out = []
            for k, item in v.items():
                for one in _as_list(item):
                    one = _text_to_bi(one) if isinstance(one, str) else dict(one or {})
                    if one.get("en") or one.get("vi"):
                        out.append({"type": k, **one})
            return out
        return [v]
    return [v]


def _to_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        vals = [str(x) for x in (v.get("en"), v.get("vi")) if x] or [str(x) for x in v.values() if x]
        # {"en": "JSR Nano", "vi": "JSR Nano"} -> "JSR Nano"
        return " / ".join(dict.fromkeys(vals))
    if isinstance(v, (list, tuple)):
        return ", ".join(_to_str(x) for x in v if x)
    return str(v)


def _to_num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"-?\d+(?:\.\d+)?", v)
        return float(m.group()) if m else None
    return None


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # where a bare string goes when the model sends one instead of an object (None = handled by subclass/ignored)
    _text_field: ClassVar[Optional[str]] = None

    @model_validator(mode="before")
    @classmethod
    def _lenient(cls, data):
        if cls in (Bi, Note):
            pass
        elif data is None:
            return {}
        elif isinstance(data, (str, int, float)) and not isinstance(data, bool):
            data = {cls._text_field: data} if cls._text_field else {}
        elif not isinstance(data, dict) and not isinstance(data, BaseModel):
            return {}
        if isinstance(data, dict):
            data = dict(data)
            for name, f in cls.model_fields.items():
                ann = str(f.annotation)
                if name in data and ann.startswith("list["):
                    items = _as_list(data[name])
                    if ann == "list[str]":
                        items = [x if isinstance(x, str) else
                                 " / ".join(str(y) for y in x.values() if y) if isinstance(x, dict) else str(x)
                                 for x in items if x is not None]
                    elif ann == "list[float]":
                        items = [x for x in items if isinstance(x, (int, float)) or
                                 (isinstance(x, str) and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", x))]
                    data[name] = items
                elif name in data and ann in ("<class 'str'>",):
                    data[name] = _to_str(data[name])
                elif name in data and ann in ("<class 'float'>", "<class 'int'>", "typing.Optional[float]",
                                              "Optional[float]", "float | None"):
                    num = _to_num(data[name])
                    if num is None:
                        data.pop(name)
                    else:
                        data[name] = int(num) if ann == "<class 'int'>" else num
        return data


class Bi(_M):
    en: str = ""
    vi: str = ""

    @model_validator(mode="before")
    @classmethod
    def _from_str(cls, data):
        if data is None:
            return {}
        if isinstance(data, (str, int, float)):
            return _text_to_bi(str(data))
        return data

    @field_validator("en", "vi", mode="before")
    @classmethod
    def _s(cls, v):
        return "" if v is None else str(v)


class Source(_M):
    _text_field: ClassVar[Optional[str]] = "url"
    title: str = ""
    url: str = ""


class Parameter(_M):
    _text_field: ClassVar[Optional[str]] = "name"
    name: str = ""
    value: str = ""
    unit: str = ""

    @field_validator("value", "unit", "name", mode="before")
    @classmethod
    def _s(cls, v):
        return "" if v is None else str(v)


class Indicator(_M):
    _text_field: ClassVar[Optional[str]] = "name"
    name: str = ""
    color: str = ""
    state: str = ""  # on | off | blinking | unknown


class Checks(_M):
    _text_field: ClassVar[Optional[str]] = "screen_text"
    screen_text: list[str] = Field(default_factory=list)
    parameters: list[Parameter] = Field(default_factory=list)
    indicators: list[Indicator] = Field(default_factory=list)


NoteType = Literal["warning", "caution", "tip", "common_error", "note"]


class Note(_M):
    type: str = "note"
    en: str = ""
    vi: str = ""

    @model_validator(mode="before")
    @classmethod
    def _from_str(cls, data):
        if isinstance(data, str):
            return _text_to_bi(data)
        if isinstance(data, dict) and "en" not in data and "vi" not in data:
            # {"text": ...} or {"warning": "..."}
            for k, v in data.items():
                if k in NOTE_TYPES:
                    return {"type": k, **(_text_to_bi(v) if isinstance(v, str) else dict(v or {}))}
            txt = data.get("text") or data.get("content") or ""
            return {"type": data.get("type", "note"), **_text_to_bi(str(txt))}
        return data


class Evidence(_M):
    _text_field: ClassVar[Optional[str]] = "action"
    speech: str = ""
    screen: str = ""
    action: str = ""


class Step(_M):
    _text_field: ClassVar[Optional[str]] = "action"
    no: int = 0
    t_start: float = 0
    t_end: Optional[float] = None
    keyframes: list[str] = Field(default_factory=list)
    action: Bi = Field(default_factory=Bi)
    checks: Checks = Field(default_factory=Checks)
    notes: list[Note] = Field(default_factory=list)
    evidence: Evidence = Field(default_factory=Evidence)
    confidence: float = 0.0
    edited: bool = False


class Section(_M):
    _text_field: ClassVar[Optional[str]] = "title"
    kind: str = "operation"  # preparation | operation | shutdown | standby | troubleshooting
    title: Bi = Field(default_factory=Bi)
    steps: list[Step] = Field(default_factory=list)


class Safety(_M):
    ppe: list[Bi] = Field(default_factory=list)
    prerequisites: list[Bi] = Field(default_factory=list)
    mandatory_warnings: list[Note] = Field(default_factory=list)


class General(_M):
    equipment: Bi = Field(default_factory=Bi)
    model: str = ""
    purpose: Bi = Field(default_factory=Bi)
    summary: Bi = Field(default_factory=Bi)
    safety: Safety = Field(default_factory=Safety)


class GlossaryEntry(_M):
    _text_field: ClassVar[Optional[str]] = "term"
    term: str = ""
    heard_as: str = ""
    category: str = "process"  # button | parameter | error_code | equipment | process | indicator | material
    vi: str = ""
    explain_en: str = ""
    explain_vi: str = ""
    context_t: list[float] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    confidence: float = 0.0


class VideoRef(_M):
    id: str = ""
    file: str = ""
    duration_s: float = 0
    language: str = ""


class SOP(_M):
    schema_version: str = SCHEMA_VERSION
    video: VideoRef = Field(default_factory=VideoRef)
    general: General = Field(default_factory=General)
    glossary: list[GlossaryEntry] = Field(default_factory=list)
    sections: list[Section] = Field(default_factory=list)
    open_questions: list[Bi] = Field(default_factory=list)
    generated_by: str = ""
    generated_at: str = ""


def normalize(raw: dict) -> dict:
    sop = SOP.model_validate(raw)
    n = 1
    for sec in sop.sections:
        for st in sec.steps:
            st.no = n
            n += 1
            # drop blank lines left over from editing
            st.checks.screen_text = [x.strip() for x in st.checks.screen_text if x and x.strip()]
            st.checks.parameters = [p for p in st.checks.parameters if p.name.strip() or p.value.strip()]
            st.checks.indicators = [i for i in st.checks.indicators if i.name.strip() or i.color.strip() or i.state.strip()]
    return sop.model_dump()


def json_schema() -> dict:
    return SOP.model_json_schema()
