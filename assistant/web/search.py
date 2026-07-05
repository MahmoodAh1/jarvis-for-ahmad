"""Web and news search via DuckDuckGo (ddgs) — keyless."""

from __future__ import annotations

from assistant.automation.common import run_blocking


def _search_sync(query: str, max_results: int, backend: str) -> str:
    from ddgs import DDGS

    with DDGS() as ddgs:
        method = ddgs.news if backend == "news" else ddgs.text
        results = list(method(query, max_results=max_results))
    if not results:
        return f"No results for {query!r}."
    lines: list[str] = []
    for item in results:
        title = item.get("title", "?")
        body = (item.get("body") or item.get("excerpt") or "").strip()
        href = item.get("href") or item.get("url", "")
        lines.append(f"- {title}\n  {body[:200]}\n  {href}")
    return "\n".join(lines)


async def web_search(query: str, max_results: int = 5) -> str:
    return await run_blocking(_search_sync, query, max_results, "text")


async def news_search(query: str, max_results: int = 5) -> str:
    return await run_blocking(_search_sync, query, max_results, "news")
