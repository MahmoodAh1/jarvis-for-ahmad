"""Register web capability tools (all SAFE — read-only network access)."""

from __future__ import annotations

from loguru import logger

from assistant.config.settings import WebSettings
from assistant.core.errors import JarvisError
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry
from assistant.web import finance, search, weather, wikipedia


def _guard(coro_fn):
    """Wrap a web handler so network failures become readable tool errors."""

    async def wrapper(*args, **kwargs):
        try:
            return await coro_fn(*args, **kwargs)
        except JarvisError:
            raise
        except Exception as exc:
            logger.warning("Web tool {} failed: {}", coro_fn.__name__, exc)
            return f"That web request failed: {exc}"

    return wrapper


def register_web_tools(registry: ToolRegistry, settings: WebSettings) -> None:
    max_results = settings.max_search_results

    async def do_search(query: str) -> str:
        return await search.web_search(query, max_results)

    registry.register(
        ToolSpec(
            name="web.search",
            description="Search the web and return top results with links.",
            parameters_schema={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        ),
        _guard(do_search),
    )

    async def do_news(query: str) -> str:
        return await search.news_search(query, max_results)

    registry.register(
        ToolSpec(
            name="web.news",
            description="Search recent news articles on a topic.",
            parameters_schema={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        ),
        _guard(do_news),
    )

    registry.register(
        ToolSpec(
            name="web.weather",
            description="Get current weather for a city or place.",
            parameters_schema={
                "type": "object",
                "properties": {"location": {"type": "string"}},
                "required": ["location"],
            },
        ),
        _guard(weather.get_weather),
    )

    registry.register(
        ToolSpec(
            name="web.wikipedia",
            description="Get a short Wikipedia summary for a topic.",
            parameters_schema={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        ),
        _guard(wikipedia.wikipedia_summary),
    )

    registry.register(
        ToolSpec(
            name="web.stock",
            description="Get the latest stock price for a ticker symbol (e.g. AAPL).",
            parameters_schema={
                "type": "object",
                "properties": {"symbol": {"type": "string"}},
                "required": ["symbol"],
            },
        ),
        _guard(finance.get_stock),
    )

    async def do_crypto(coin: str, vs_currency: str = "usd") -> str:
        return await finance.get_crypto(coin, vs_currency)

    registry.register(
        ToolSpec(
            name="web.crypto",
            description="Get a cryptocurrency price (coin id like 'bitcoin', 'ethereum').",
            parameters_schema={
                "type": "object",
                "properties": {
                    "coin": {"type": "string"},
                    "vs_currency": {"type": "string", "description": "default usd"},
                },
                "required": ["coin"],
            },
        ),
        _guard(do_crypto),
    )
