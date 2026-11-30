from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable, Protocol, Union


@dataclass
class Image:
    data: bytes
    mime: str = "image/jpeg"
    label: str = ""


Part = Union[str, Image]


class ProviderError(RuntimeError):
    pass


class ProviderBusy(ProviderError):
    """Server overloaded / timing out (503/504) on every model: caller may retry with a smaller request."""


class Provider(Protocol):
    name: str

    def generate_json(self, *, task: str, system: str, parts: list[Part], model: str | None = None,
                      log: Callable[[str], None] | None = None) -> dict | list: ...


def parse_json(text: str):
    """Lenient JSON extraction (models sometimes wrap output in ``` fences)."""
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
        end = max(text.rfind("}"), text.rfind("]"))
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise
