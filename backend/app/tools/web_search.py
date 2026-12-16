from __future__ import annotations

import asyncio
from functools import lru_cache


@lru_cache(maxsize=256)
def _search(query: str, max_results: int) -> tuple[tuple[str, str, str], ...]:
    from duckduckgo_search import DDGS

    with DDGS() as ddgs:
        rows = list(ddgs.text(query, max_results=max_results))
    return tuple((r.get("title", ""), r.get("href", ""), r.get("body", "")) for r in rows)


async def web_search(query: str, max_results: int = 4) -> list[dict[str, str]]:
    """DuckDuckGo results as {title, url, snippet}; empty list on any failure."""
    try:
        rows = await asyncio.wait_for(asyncio.to_thread(_search, query, max_results), timeout=10)
    except Exception:
        return []
    return [{"title": t, "url": u, "snippet": s} for t, u, s in rows]
