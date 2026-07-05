"""Stocks (Yahoo Finance public JSON) and crypto (CoinGecko) — both keyless."""

from __future__ import annotations

from typing import Any

from assistant.web.client import get_json

_YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
_COINGECKO = "https://api.coingecko.com/api/v3/simple/price"


def format_quote(symbol: str, result: dict[str, Any]) -> str:
    meta = result.get("meta", {})
    price = meta.get("regularMarketPrice")
    if price is None:
        return f"No quote found for {symbol!r}."
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    currency = meta.get("currency", "")
    change = ""
    if prev:
        delta = price - prev
        pct = delta / prev * 100
        change = f" ({'+' if delta >= 0 else ''}{delta:.2f}, {pct:+.2f}%)"
    return f"{meta.get('symbol', symbol)}: {price} {currency}{change}"


async def get_stock(symbol: str) -> str:
    try:
        data = await get_json(
            _YAHOO + symbol.upper(), {"interval": "1d", "range": "5d"}
        )
    except Exception:
        return f"Could not fetch a quote for {symbol!r}."
    results = (data.get("chart", {}).get("result")) or []
    if not results:
        return f"No quote found for {symbol!r}."
    return format_quote(symbol, results[0])


def format_crypto(coin: str, vs: str, data: dict[str, Any]) -> str:
    entry = data.get(coin.lower())
    if not entry or vs.lower() not in entry:
        return f"No price found for {coin!r} in {vs!r}."
    price = entry[vs.lower()]
    change = entry.get(f"{vs.lower()}_24h_change")
    change_str = f" ({change:+.2f}% 24h)" if change is not None else ""
    return f"{coin} = {price} {vs.upper()}{change_str}"


async def get_crypto(coin: str, vs_currency: str = "usd") -> str:
    data = await get_json(
        _COINGECKO,
        {
            "ids": coin.lower(),
            "vs_currencies": vs_currency.lower(),
            "include_24hr_change": "true",
        },
    )
    return format_crypto(coin, vs_currency, data)
