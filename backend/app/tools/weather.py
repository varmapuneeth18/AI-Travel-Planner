from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx

from app.schemas.trip import WeatherSummary

_FORECAST = "https://api.open-meteo.com/v1/forecast"
_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
_DAILY = "temperature_2m_max,temperature_2m_min,precipitation_sum"
_MONTHS = [
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
]  # fmt: skip


def resolve_window(
    start_date: str | None, month: str | None, days: int, today: date | None = None
) -> tuple[date, date] | None:
    """Pick the date window to check weather for; None if the user gave no timing."""
    today = today or date.today()
    if start_date:
        try:
            start = date.fromisoformat(start_date)
        except ValueError:
            return None
        return start, start + timedelta(days=max(days - 1, 0))
    if month and month.strip().lower() in _MONTHS:
        m = _MONTHS.index(month.strip().lower()) + 1
        year = today.year if m >= today.month else today.year + 1
        start = date(year, m, 10)
        return start, start + timedelta(days=max(days - 1, 0))
    return None


def summarize(
    highs: list[float], lows: list[float], precip: list[float], basis: str
) -> WeatherSummary:
    pairs = [
        (h, lo, p)
        for h, lo, p in zip(highs, lows, precip, strict=False)
        if h is not None and lo is not None
    ]
    if not pairs:
        return WeatherSummary(note="No weather data available.")
    avg_high = sum(p[0] for p in pairs) / len(pairs)
    avg_low = sum(p[1] for p in pairs) / len(pairs)
    rainy = sum(1 for p in pairs if (p[2] or 0) >= 1.0)
    label = "forecast" if basis == "forecast" else "typical (last year, same dates)"
    return WeatherSummary(
        basis=basis,  # type: ignore[arg-type]
        avg_high_c=round(avg_high, 1),
        avg_low_c=round(avg_low, 1),
        rainy_days=rainy,
        days_sampled=len(pairs),
        note=f"{label}: highs ~{avg_high:.0f}°C, lows ~{avg_low:.0f}°C, {rainy}/{len(pairs)} rainy days",
    )


async def get_weather(
    lat: float, lon: float, window: tuple[date, date] | None
) -> WeatherSummary | None:
    if window is None:
        return None
    start, end = window
    today = date.today()
    use_forecast = today <= start and end <= today + timedelta(days=15)
    if use_forecast:
        url, s, e, basis = _FORECAST, start, end, "forecast"
    else:
        # Beyond forecast range or in the past: use the same dates last available year.
        shift = 1
        while start.replace(year=start.year - shift) > today - timedelta(days=7):
            shift += 1
        s = start.replace(year=start.year - shift)
        e = s + (end - start)
        url, basis = _ARCHIVE, "last_year_same_dates"
    params: dict[str, Any] = {
        "latitude": lat,
        "longitude": lon,
        "daily": _DAILY,
        "timezone": "auto",
        "start_date": s.isoformat(),
        "end_date": e.isoformat(),
    }
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            daily = resp.json()["daily"]
    except (httpx.HTTPError, KeyError, ValueError):
        return None
    return summarize(
        daily["temperature_2m_max"], daily["temperature_2m_min"], daily["precipitation_sum"], basis
    )
