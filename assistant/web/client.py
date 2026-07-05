"""Shared async HTTP client for web tools.

One lazily-created httpx client with a sane timeout and a browser-ish
User-Agent (some public APIs reject the default). Closed on shutdown via the
web tools' lifecycle hook.
"""

from __future__ import annotations

from typing import Any

import httpx

_USER_AGENT = "Jarvis/0.1 (personal assistant; +https://github.com/)"
_client: httpx.AsyncClient | None = None


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(15.0),
            headers={"User-Agent": _USER_AGENT},
            follow_redirects=True,
        )
    return _client


async def get_json(url: str, params: dict[str, Any] | None = None) -> Any:
    response = await get_client().get(url, params=params)
    response.raise_for_status()
    return response.json()


async def close_client() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None
