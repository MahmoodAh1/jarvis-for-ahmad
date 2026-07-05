"""Web capability parsers (pure — no network)."""

from __future__ import annotations

from assistant.web.finance import format_crypto, format_quote
from assistant.web.weather import format_weather
from assistant.web.wikipedia import format_summary


def test_format_weather() -> None:
    current = {
        "weather_code": 3,
        "temperature_2m": 18.4,
        "apparent_temperature": 17.0,
        "relative_humidity_2m": 65,
        "wind_speed_10m": 12,
    }
    out = format_weather("Lahore, Punjab, Pakistan", current)
    assert "overcast" in out
    assert "18.4°C" in out
    assert "65%" in out


def test_format_weather_unknown_code() -> None:
    out = format_weather("Nowhere", {"weather_code": 4242, "temperature_2m": 1})
    assert "unknown conditions" in out


def test_format_summary() -> None:
    assert "Python" in format_summary({"title": "Python", "extract": "A language."})
    assert "No summary" in format_summary({"title": "X", "extract": "  "})


def test_format_quote_with_change() -> None:
    meta = {
        "symbol": "AAPL",
        "regularMarketPrice": 195.0,
        "chartPreviousClose": 190.0,
        "currency": "USD",
    }
    out = format_quote("AAPL", {"meta": meta})
    assert "AAPL" in out
    assert "195" in out
    assert "+5.00" in out
    assert "+2.63%" in out


def test_format_quote_missing() -> None:
    assert "No quote" in format_quote("ZZZZ", {"meta": {}})


def test_format_crypto() -> None:
    data = {"bitcoin": {"usd": 65000, "usd_24h_change": -1.5}}
    out = format_crypto("bitcoin", "usd", data)
    assert "65000" in out
    assert "-1.50%" in out


def test_format_crypto_missing() -> None:
    assert "No price" in format_crypto("dogecoin", "usd", {})
