"""Terminology research: collect unclear terms -> free web search (DuckDuckGo) -> LLM decides the
meaning in this video's context. Results are cached in SQLite and shared across videos."""
from __future__ import annotations

from collections import OrderedDict
from typing import Callable

from .. import db
from . import prompts

DEFAULT_QUERY_SUFFIX = " semiconductor cleanroom equipment"


def collect_terms(observations: list[dict], limit: int) -> "OrderedDict[str, dict]":
    found: "OrderedDict[str, dict]" = OrderedDict()
    for o in observations:
        for term in o.get("unclear_terms") or []:
            term = str(term).strip()
            if not term or len(term) > 80:
                continue
            k = db.term_key(term)
            ent = found.setdefault(k, {"term": term, "contexts": [], "times": []})
            if len(ent["contexts"]) < 3:
                ctx = " | ".join(x for x in [o.get("speech", ""), "; ".join(o.get("screen_text") or [])] if x)
                ent["contexts"].append(f"t={o.get('t')}: {ctx[:300]}")
            ent["times"].append(o.get("t"))
    # most frequent first
    ordered = sorted(found.items(), key=lambda kv: -len(kv[1]["times"]))[:limit]
    return OrderedDict(ordered)


def web_search(term: str, equipment_hint: str, n: int = 4) -> list[dict]:
    try:
        from ddgs import DDGS
    except ImportError:
        return []
    query = f'"{term}" {equipment_hint or ""}{DEFAULT_QUERY_SUFFIX}'.strip()
    try:
        rows = DDGS().text(query, max_results=n) or []
    except Exception:  # network errors / rate limits from the search engine should not kill the job
        try:
            rows = DDGS().text(f"{term}{DEFAULT_QUERY_SUFFIX}", max_results=n) or []
        except Exception:
            rows = []
    return [{"title": r.get("title", ""), "url": r.get("href") or r.get("url", ""), "snippet": (r.get("body") or "")[:400]}
            for r in rows if (r.get("href") or r.get("url"))]


def research(provider, observations: list[dict], settings: dict, equipment_hint: str,
             progress: Callable[[float, str], None], log: Callable[[str], None]) -> list[dict]:
    terms = collect_terms(observations, int(settings.get("max_terms") or 30))
    out: list[dict] = []
    todo = []
    for k, ent in terms.items():
        cached = db.get_term(ent["term"])
        if cached:
            c = dict(cached)
            c["context_t"] = sorted({t for t in ent["times"] if t is not None})[:10]
            c["cached"] = True
            out.append(c)
        else:
            todo.append(ent)
    if not todo:
        return out
    for i, ent in enumerate(todo):
        progress(i / len(todo) * 0.7, f"Tra cứu web: {ent['term']} ({i + 1}/{len(todo)})")
        ent["search_results"] = web_search(ent["term"], equipment_hint) if settings.get("web_search", True) else []
    # one LLM call per 10 terms
    for bi in range(0, len(todo), 10):
        batch = todo[bi:bi + 10]
        progress(0.7 + 0.3 * bi / len(todo), "Đối chiếu nghĩa thuật ngữ với ngữ cảnh video...")
        payload = {"equipment_hint": equipment_hint,
                   "terms": [{"term": e["term"], "video_context": e["contexts"], "search_results": e["search_results"]}
                             for e in batch]}
        res = provider.generate_json(task="terms", system=prompts.TERMS_SYSTEM,
                                     parts=[prompts.input_block(payload)], log=log)
        rows = res.get("terms", []) if isinstance(res, dict) else res
        allowed = {r["url"] for e in batch for r in e["search_results"]}
        for e, r in zip(batch, rows):
            if not isinstance(r, dict):
                continue
            # keep only URLs that were really returned by the search (no invented sources)
            r["sources"] = [s for s in (r.get("sources") or []) if isinstance(s, dict) and s.get("url") in allowed]
            r["context_t"] = sorted({t for t in e["times"] if t is not None})[:10]
            r.setdefault("term", e["term"])
            db.put_term(e["term"], r)
            if r.get("term") and db.term_key(r["term"]) != db.term_key(e["term"]):
                db.put_term(r["term"], r)
            out.append(r)
    return out
