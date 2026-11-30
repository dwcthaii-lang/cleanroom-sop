"""Google Gemini (free tier friendly).

- hard per-request timeout (a stalled connection can never freeze a job)
- throttle to N requests/minute, retry per-minute 429s with the server-suggested delay
- several API keys: when one key's daily quota is used up (or the key is invalid) switch to the next
- per key: main model first, then a lighter fallback model
"""
from __future__ import annotations

import re
import threading
import time
from typing import Callable

from .base import Image, Part, ProviderBusy, ProviderError, parse_json

MAX_ATTEMPTS = 6


class _KeyDead(Exception):
    """This key can't be used any more today (daily quota on every model, or invalid key)."""


class GeminiProvider:
    name = "gemini"

    def __init__(self, settings: dict):
        keys = [settings.get("gemini_api_key") or ""] + list(settings.get("gemini_backup_keys") or [])
        self.keys = [k.strip() for k in keys if k and k.strip()]
        if not self.keys:
            raise ProviderError("Chưa nhập Gemini API key (Cài đặt → Gemini API key).")
        self.settings = settings
        self.timeout_ms = int(float(settings.get("request_timeout_s") or 180) * 1000)
        self.min_interval = 60.0 / max(float(settings.get("requests_per_minute") or 5), 1.0)
        self._last = 0.0
        self._lock = threading.Lock()
        self._clients: dict[int, object] = {}
        self.key_idx = 0
        self.dead: set[int] = set()
        self.cool: dict[str, float] = {}          # model -> time until which it is treated as overloaded
        self.spent: set[tuple[int, str]] = set()  # (key, model) whose daily quota is used up

    def _client(self, i: int):
        if i not in self._clients:
            from google import genai
            from google.genai import types

            self._clients[i] = genai.Client(api_key=self.keys[i], http_options=types.HttpOptions(
                timeout=self.timeout_ms, retry_options=types.HttpRetryOptions(attempts=1)))
        return self._clients[i]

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
        from google.genai import types

        contents = []
        for p in parts:
            if isinstance(p, Image):
                if p.label:
                    contents.append(p.label)
                contents.append(types.Part.from_bytes(data=p.data, mime_type=p.mime))
            else:
                contents.append(p)
        cfg = types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json",
                                          temperature=0.2)
        models = [model or self._model_for(task)]
        fb = self.settings.get("fallback_model")
        if fb and fb not in models:
            models.append(fb)

        last_err: Exception | None = None
        while True:
            alive = [i for i in range(len(self.keys)) if i not in self.dead]
            if not alive:
                break
            if self.key_idx in self.dead:
                self.key_idx = alive[0]
            i = self.key_idx
            # skip models already out of quota on this key; try models that were overloaded recently last
            now = time.time()
            order = [m for m in models if (i, m) not in self.spent]
            order.sort(key=lambda m: self.cool.get(m, 0) > now)
            try:
                if not order:
                    raise _KeyDead("hết quota miễn phí trong ngày")
                return self._call_key(i, order, contents, cfg, log)
            except _KeyDead as e:
                last_err = e
                self.dead.add(i)
                rest = [k for k in range(len(self.keys)) if k not in self.dead]
                if log:
                    log(f"Key #{i + 1}: {e}." + (f" Chuyển sang key #{rest[0] + 1}." if rest else ""))
        if last_err and "quota" in str(last_err):
            raise ProviderError(
                f"Đã hết quota Gemini miễn phí của hôm nay trên cả {len(self.keys)} key. Kết quả đã phân tích được "
                "lưu lại; thêm key ở project Google khác (Cài đặt) hoặc ngày mai (sau 15:00 giờ VN / 16:00 giờ Đài Loan) "
                "mở video và bấm 'Chạy tiếp'.")
        raise ProviderError(f"Gọi Gemini thất bại: {str(last_err)[:500]}")

    def _call_key(self, i: int, models: list[str], contents, cfg, log):
        from google.genai import errors

        client = self._client(i)
        tag = f"Key #{i + 1}" if len(self.keys) > 1 else "Gemini"
        exhausted, missing, busy = [], [], []
        last_err: Exception | None = None
        for m in models:
            for attempt in range(MAX_ATTEMPTS):
                self._throttle()
                try:
                    resp = client.models.generate_content(model=m, contents=contents, config=cfg)
                    text = resp.text or ""
                    if not text.strip():
                        last_err = ProviderError("mô hình trả về rỗng")
                        if log:
                            log(f"{tag} / {m}: trả về rỗng, thử lại...")
                        continue
                    try:
                        return parse_json(text)
                    except ValueError as e:
                        last_err = e
                        if log:
                            log(f"{tag} / {m}: JSON trả về không hợp lệ, thử lại...")
                        continue
                except errors.ClientError as e:
                    last_err = e
                    code, msg = getattr(e, "code", None), str(e)
                    if code == 429:
                        if "perday" in msg.lower().replace(" ", "").replace("_", "") or "per day" in msg.lower():
                            exhausted.append(m)
                            self.spent.add((i, m))
                            if log:
                                log(f"{tag} / {m}: hết quota miễn phí trong ngày.")
                            break
                        delay = min(_retry_delay(msg) or 20 * (attempt + 1), 120)
                        if log:
                            log(f"{tag} / {m}: vượt giới hạn tốc độ (429), chờ {delay:.0f}s rồi thử lại ({attempt + 1}/{MAX_ATTEMPTS})...")
                        time.sleep(delay)
                        continue
                    if code == 404:
                        missing.append(m)
                        if log:
                            log(f"Không tìm thấy mô hình '{m}'. Kiểm tra tên mô hình trong Cài đặt.")
                        break
                    if code in (400, 401, 403) and ("api key" in msg.lower() or "permission" in msg.lower()):
                        raise _KeyDead("API key không hợp lệ hoặc không có quyền")
                    raise ProviderError(f"Gemini lỗi {code}: {msg[:500]}")
                except errors.ServerError as e:
                    # 503 = model overloaded, 504 = request took too long. Don't hammer one model:
                    # after 2 tries move on to the fallback model; if all are busy the caller splits the batch.
                    last_err = e
                    if attempt >= 1:
                        busy.append(m)
                        self.cool[m] = time.time() + 300
                        if log:
                            log(f"{tag} / {m}: máy chủ Gemini quá tải ({getattr(e, 'code', '')}), chuyển mô hình khác...")
                        break
                    delay = 15
                    if log:
                        log(f"{tag} / {m}: máy chủ Gemini bận ({getattr(e, 'code', '')}), thử lại sau {delay}s...")
                    time.sleep(delay)
                except Exception as e:  # noqa: BLE001  timeouts / network errors
                    last_err = e
                    delay = 10 * (attempt + 1)
                    if log:
                        log(f"{tag} / {m}: lỗi mạng hoặc quá {self.timeout_ms // 1000}s không phản hồi "
                            f"({type(e).__name__}), thử lại sau {delay}s...")
                    time.sleep(delay)
        if busy and len(busy) + len(exhausted) + len(missing) == len(models):
            raise ProviderBusy("Máy chủ Gemini đang quá tải (503/504) trên mọi mô hình")
        if exhausted and len(exhausted) + len(missing) == len(models):
            raise _KeyDead("hết quota miễn phí trong ngày")
        if missing and len(missing) == len(models):
            raise ProviderError(f"Không tìm thấy mô hình {', '.join(missing)}. Sửa tên mô hình trong Cài đặt "
                                "(xem danh sách ở aistudio.google.com).")
        raise ProviderError(f"Gọi Gemini thất bại sau nhiều lần thử: {str(last_err)[:500]}")


def _retry_delay(msg: str) -> float | None:
    m = re.search(r"retry(?:Delay)?['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", msg, re.I) or \
        re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.I)
    return float(m.group(1)) + 1 if m else None
