"""SOP JSON schema (pydantic). Lenient on input so imperfect model output still validates."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "1.0"


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Bi(_M):
    en: str = ""
    vi: str = ""


class Source(_M):
    title: str = ""
    url: str = ""


class Parameter(_M):
    name: str = ""
    value: str = ""
    unit: str = ""

    @field_validator("value", "unit", "name", mode="before")
    @classmethod
    def _s(cls, v):
        return "" if v is None else str(v)


class Indicator(_M):
    name: str = ""
    color: str = ""
    state: str = ""  # on | off | blinking | unknown


class Checks(_M):
    screen_text: list[str] = Field(default_factory=list)
    parameters: list[Parameter] = Field(default_factory=list)
    indicators: list[Indicator] = Field(default_factory=list)


NoteType = Literal["warning", "caution", "tip", "common_error", "note"]


class Note(_M):
    type: str = "note"
    en: str = ""
    vi: str = ""


class Evidence(_M):
    speech: str = ""
    screen: str = ""
    action: str = ""


class Step(_M):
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
