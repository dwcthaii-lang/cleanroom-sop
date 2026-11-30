"""Google Gemini (free tier friendly): throttled, retries on 429, falls back to a lighter model."""
from __future__ import annotations

import re
import threading
import time
from typing import Callable

from .base import Image, Part, ProviderError, parse_json


class GeminiProvider:
    name = "gemini"

    def __init__(self, settings: dict):
        from google import genai

        key = settings.get("gemini_api_key")
        if not key:
            raise ProviderError("Chưa nhập Gemini API key (Cài đặt → Gemini API key).")
        self.client = genai.Client(api_key=key)
        self.settings = settings
        self.min_interval = 60.0 / max(float(settings.get("requests_per_minute") or 8), 1.0)
        self._last = 0.0
        self._lock = threading.Lock()

    def _throttle(self):
        with self._lock:
            wait = self._last + self.min_interval - time.time()
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()

    def _model_for(self, task: str) -> str:
        return self.settings["synthesis_model"] if task in ("synthesis", "terms") else self.settings["analysis_model"]

    def generate_json(self, *, task: str, system: str, parts: list[Part], model: str | None = None,
                      log: Callable[[str], None] | None = None):
        from google.genai import errors, types

        contents = []
        for p in parts:
            if isinstance(p, Image):
                if p.label:
                    contents.append(p.label)
                contents.append(types.Part.from_bytes(data=p.data, mime_type=p.mime))
            else:
                contents.append(p)
        cfg = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            temperature=0.2,
        )
        models = [model or self._model_for(task)]
        fb = self.settings.get("fallback_model")
        if fb and fb not in models:
            models.append(fb)
        last_err: Exception | None = None
        for m in models:
            for attempt in range(6):
                self._throttle()
                try:
                    resp = self.client.models.generate_content(model=m, contents=contents, config=cfg)
                    text = resp.text or ""
                    if not text.strip():
                        raise ProviderError("Mô hình trả về rỗng (có thể bị bộ lọc an toàn chặn).")
                    return parse_json(text)
                except errors.ClientError as e:
                    last_err = e
                    code = getattr(e, "code", None)
                    msg = str(e)
                    if code == 429:
                        daily = "per day" in msg.lower() or "PerDay" in msg
                        if daily:
                            if log:
                                log(f"{m}: hết quota trong ngày, chuyển sang mô hình dự phòng.")
                            break
                        delay = _retry_delay(msg) or min(60, 10 * (attempt + 1))
                        if log:
                            log(f"{m}: bị giới hạn tốc độ (429), chờ {delay:.0f}s rồi thử lại...")
                        time.sleep(delay)
                        continue
                    if code == 404:
                        if log:
                            log(f"Không tìm thấy mô hình '{m}'. Kiểm tra tên mô hình trong Cài đặt.")
                        break
                    if code in (400, 401, 403) and ("API key" in msg or "PERMISSION" in msg.upper()):
                        raise ProviderError(f"Gemini API key không hợp lệ hoặc không có quyền: {msg[:300]}")
                    raise ProviderError(f"Gemini lỗi {code}: {msg[:500]}")
                except errors.ServerError as e:
                    last_err = e
                    delay = 5 * (attempt + 1)
                    if log:
                        log(f"{m}: máy chủ Gemini bận ({getattr(e, 'code', '')}), thử lại sau {delay}s...")
                    time.sleep(delay)
                except ValueError as e:  # JSON parse
                    last_err = e
                    if log:
                        log(f"{m}: JSON trả về không hợp lệ, thử lại...")
        raise ProviderError(f"Gọi Gemini thất bại sau nhiều lần thử: {str(last_err)[:500]}")


def _retry_delay(msg: str) -> float | None:
    m = re.search(r"retry(?:Delay)?['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", msg, re.I) or \
        re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.I)
    return float(m.group(1)) + 1 if m else None
