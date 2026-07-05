"""Weather via Open-Meteo (keyless): geocode a place, then fetch current conditions."""

from __future__ import annotations

from typing import Any

from assistant.web.client import get_json

_GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST = "https://api.open-meteo.com/v1/forecast"

# WMO weather codes -> description (abbreviated to the common cases).
_WMO = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "rime fog",
    51: "light drizzle",
    53: "drizzle",
    55: "dense drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    80: "rain showers",
    81: "rain showers",
    82: "violent rain showers",
    95: "thunderstorm",
    96: "thunderstorm with hail",
    99: "thunderstorm with heavy hail",
}


def format_weather(place: str, current: dict[str, Any]) -> str:
    code = int(current.get("weather_code", -1))
    desc = _WMO.get(code, "unknown conditions")
    temp = current.get("temperature_2m")
    feels = current.get("apparent_temperature")
    humidity = current.get("relative_humidity_2m")
    wind = current.get("wind_speed_10m")
    return (
        f"Weather in {place}: {desc}, {temp}°C (feels like {feels}°C), "
        f"humidity {humidity}%, wind {wind} km/h."
    )


async def get_weather(location: str) -> str:
    geo = await get_json(_GEOCODE, {"name": location, "count": 1})
    results = geo.get("results") or []
    if not results:
        return f"Could not find a place called {location!r}."
    place = results[0]
    label = ", ".join(
        str(place[k]) for k in ("name", "admin1", "country") if place.get(k)
    )
    forecast = await get_json(
        _FORECAST,
        {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": (
                "temperature_2m,apparent_temperature,relative_humidity_2m,"
                "weather_code,wind_speed_10m"
            ),
        },
    )
    return format_weather(label, forecast.get("current", {}))
