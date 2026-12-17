from __future__ import annotations

import math
import time
from dataclasses import dataclass

import httpx

_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
_OSRM_URL = "https://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}"
_TTL = 6 * 3600
_cache: dict[tuple, tuple[float, object]] = {}


@dataclass
class Place:
    name: str
    lat: float
    lon: float
    country: str = ""


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


_MAX_CACHE = 2000


def _remember(key: tuple, value: object) -> None:
    if len(_cache) >= _MAX_CACHE:
        _cache.pop(next(iter(_cache)))  # evict the oldest entry
    _cache[key] = (time.time(), value)


def _cached(key: tuple):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < _TTL:
        return hit[1]
    return None


_ALIASES = {
    "usa": "united states", "us": "united states", "u.s.": "united states",
    "u.s.a.": "united states", "america": "united states",
    "uk": "united kingdom", "u.k.": "united kingdom", "england": "united kingdom",
    "scotland": "united kingdom", "wales": "united kingdom",
    "uae": "united arab emirates", "holland": "netherlands", "czechia": "czech republic",
}  # fmt: skip


def normalize_hint(hint: str) -> str:
    h = hint.strip().lower()
    return _ALIASES.get(h, h)


def pick_best_place(
    results: list[dict], hints: list[str], near: tuple[float, float] | None = None
) -> dict | None:
    """Choose the geocoding hit that best matches the hints.

    Ties (no hint matched) go to the hit closest to `near` when given, else the most populous.
    """
    if not results:
        return None
    hints = [normalize_hint(h) for h in hints if h.strip()]

    def score(r: dict) -> tuple[int, float]:
        haystack = " ".join(
            str(r.get(k, "")).lower() for k in ("admin1", "admin2", "country", "country_code")
        )
        matched = sum(1 for h in hints if h in haystack)
        if near is not None:
            return (matched, -haversine_km(near[0], near[1], r["latitude"], r["longitude"]))
        return (matched, float(r.get("population") or 0))

    return max(results, key=score)


async def geocode(
    query: str, country_hint: str = "", near: tuple[float, float] | None = None
) -> Place | None:
    parts = [p for p in query.split(",") if p.strip()]
    if not parts:
        return None
    name, hints = parts[0].strip(), [*parts[1:], country_hint]
    key = (
        "geo",
        name.lower(),
        tuple(h.lower() for h in hints),
        near and (round(near[0], 1), round(near[1], 1)),
    )
    cached = _cached(key)
    if cached is not None:
        return cached if isinstance(cached, Place) else None
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.get(_GEOCODE_URL, params={"name": name, "count": 10})
            resp.raise_for_status()
            best = pick_best_place(resp.json().get("results") or [], hints, near)
    except (httpx.HTTPError, ValueError):
        return None
    place = (
        Place(best["name"], best["latitude"], best["longitude"], best.get("country", ""))
        if best
        else None
    )
    _remember(key, place)
    return place


async def driving_route(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> tuple[float, float] | None:
    """Real road distance (km) and drive time (hours) from OpenStreetMap data via OSRM."""
    key = ("osrm", round(lat1, 2), round(lon1, 2), round(lat2, 2), round(lon2, 2))
    cached = _cached(key)
    if cached is not None:
        return cached  # type: ignore[return-value]
    url = _OSRM_URL.format(lon1=lon1, lat1=lat1, lon2=lon2, lat2=lat2)
    try:
        async with httpx.AsyncClient(timeout=6) as client:
            resp = await client.get(url, params={"overview": "false"})
            resp.raise_for_status()
            route = resp.json()["routes"][0]
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return None
    out = (route["distance"] / 1000, route["duration"] / 3600)
    _remember(key, out)
    return out


def estimate_travel_hours(distance_km: float, mode: str) -> float:
    """Door-to-door rough estimate when no routing data is available."""
    if mode == "flight":
        return distance_km / 750 + 3.0  # airport time + flight
    if mode == "train":
        return distance_km * 1.2 / 100 + 0.5
    if mode == "bus":
        return distance_km * 1.3 / 60 + 0.5
    return distance_km * 1.3 / 80  # car
