from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date

from app.schemas.trip import WeatherSummary
from app.tools import geo, weather, web_search


@dataclass
class Toolbox:
    """Network-backed helpers. Tests swap these for deterministic fakes."""

    geocode: Callable[[str, str], Awaitable[geo.Place | None]] = geo.geocode
    route: Callable[[float, float, float, float], Awaitable[tuple[float, float] | None]] = (
        geo.driving_route
    )
    weather: Callable[
        [float, float, tuple[date, date] | None], Awaitable[WeatherSummary | None]
    ] = weather.get_weather
    search: Callable[[str, int], Awaitable[list[dict[str, str]]]] = web_search.web_search
