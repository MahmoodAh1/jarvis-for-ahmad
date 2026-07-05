"""Wikipedia summaries via the keyless REST API."""

from __future__ import annotations

from typing import Any

from assistant.web.client import get_json

_SEARCH = "https://en.wikipedia.org/w/rest.php/v1/search/page"
_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/"


def format_summary(data: dict[str, Any]) -> str:
    title = data.get("title", "?")
    extract = data.get("extract", "").strip()
    if not extract:
        return f"No summary available for {title}."
    return f"{title}: {extract}"


async def wikipedia_summary(query: str) -> str:
    search = await get_json(_SEARCH, {"q": query, "limit": 1})
    pages = search.get("pages") or []
    if not pages:
        return f"No Wikipedia article found for {query!r}."
    key = pages[0]["key"]
    summary = await get_json(_SUMMARY + key.replace(" ", "_"))
    return format_summary(summary)
