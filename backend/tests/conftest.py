from __future__ import annotations

import pytest
from app.core.config import get_settings
from app.pipeline.deps import Deps
from app.schemas.trip import (
    Activity,
    CandidateList,
    CandidateProposal,
    DayPlan,
    OptionDraft,
    Stay,
    TripIntent,
    WeatherSummary,
)
from app.tools import Toolbox
from app.tools.geo import Place


def make_draft(
    days: int, interest: int = 8, stay_price: float = 100, act_cost: float = 20
) -> OptionDraft:
    return OptionDraft(
        title="Trip",
        tagline="t",
        summary="s",
        interest_match=interest,
        days=[
            DayPlan(
                day=i + 1,
                theme=f"Day {i + 1}",
                morning=[Activity(name="Walk", description="d", est_cost_per_person=act_cost)],
            )
            for i in range(days)
        ],
        stays=[Stay(name="Inn", area="Centre", price_per_night=stay_price)],
        food_per_person_per_day=40,
        local_transport_per_person_per_day=10,
    )


class FakeLLM:
    """Scripted stand-in for Claude. `script` maps schema name -> callable(user_prompt)."""

    def __init__(self, **script):
        self.script = script
        self.calls: list[tuple[str, str]] = []

    async def structured(self, *, stage, system, user, schema, max_tokens=None):
        self.calls.append((stage, user))
        return self.script[schema.__name__](user)


PLACES = {
    "san jose": Place("San Jose", 37.34, -121.89, "United States"),
    "santa cruz": Place("Santa Cruz", 36.97, -122.03, "United States"),
    "monterey": Place("Monterey", 36.60, -121.89, "United States"),
    "lake tahoe": Place("Lake Tahoe", 39.09, -120.03, "United States"),
    "paris": Place("Paris", 48.85, 2.35, "France"),
}


async def fake_geocode(query, hint="", near=None):
    return PLACES.get(query.split(",")[0].strip().lower())


async def fake_route(lat1, lon1, lat2, lon2):
    return (100.0, 1.5)


async def fake_weather(lat, lon, window):
    return WeatherSummary(
        basis="forecast", avg_high_c=22, avg_low_c=12, rainy_days=1, days_sampled=4
    )


async def fake_search(q, n):
    return [{"title": "Guide", "url": "https://example.com/g", "snippet": "things to do"}]


@pytest.fixture(autouse=True)
def _isolated_logs(tmp_path, monkeypatch):
    monkeypatch.setenv("LOGS_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def toolbox():
    return Toolbox(geocode=fake_geocode, route=fake_route, weather=fake_weather, search=fake_search)


def proposals(*names, cost=100, daily=150):
    return CandidateList(
        candidates=[
            CandidateProposal(
                name=n,
                country="United States",
                why=f"{n} fits",
                best_transport="car",
                transport_round_trip_per_person=cost,
                daily_cost_per_person=daily,
                interest_match=9 - i,
            )
            for i, n in enumerate(names)
        ]
    )


@pytest.fixture
def intent_discover():
    return TripIntent(
        origin="San Jose, CA",
        days=3,
        travelers=2,
        budget_total=2000,
        max_travel_hours=4,
        interests=["beach", "food"],
    )


@pytest.fixture
def make_deps(toolbox):
    def _make(llm):
        return Deps(llm=llm, tools=toolbox, settings=get_settings())

    return _make
