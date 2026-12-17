from __future__ import annotations

from datetime import date

from app.pipeline import candidates as cand
from app.pipeline.builder import compute_budget
from app.pipeline.ranking import rank_options
from app.schemas.trip import Candidate, TripIntent, TripOption
from app.tools.geo import estimate_travel_hours, haversine_km, pick_best_place
from app.tools.weather import resolve_window, summarize

from tests.conftest import make_draft, proposals


def test_haversine_known_distance():
    # San Francisco -> Los Angeles is ~559 km
    assert 540 < haversine_km(37.77, -122.42, 34.05, -118.24) < 580


def test_pick_best_place_uses_region_hint():
    results = [
        {"name": "Paris", "country": "France", "admin1": "Ile-de-France", "population": 2_000_000},
        {"name": "Paris", "country": "United States", "admin1": "Texas", "population": 25_000},
    ]
    assert pick_best_place(results, ["texas"])["country"] == "United States"
    assert pick_best_place(results, [])["country"] == "France"  # falls back to most populous


def test_estimate_travel_hours_flight_has_airport_overhead():
    assert estimate_travel_hours(750, "flight") == 4.0
    assert estimate_travel_hours(80, "car") > 1.0


def test_resolve_window_month_rolls_to_next_year():
    start, end = resolve_window(None, "January", 3, today=date(2026, 12, 15))
    assert start == date(2027, 1, 10) and (end - start).days == 2
    assert resolve_window(None, None, 3) is None
    assert resolve_window("not-a-date", None, 3) is None


def test_weather_summary_counts_rainy_days():
    w = summarize([20, 22], [10, 12], [0.0, 3.2], "forecast")
    assert w.rainy_days == 1 and w.avg_high_c == 21.0


def test_budget_is_computed_by_code():
    intent = TripIntent(origin="x", days=3, travelers=3, budget_total=1000)
    draft = make_draft(3, stay_price=100, act_cost=10)
    b = compute_budget(intent, draft, transport_pp=50)
    lines = {line.label: line.amount for line in b.lines}
    assert lines["Getting there (round trip)"] == 150  # 50 x 3 people
    assert lines["Stay"] == 2 * 100 * 2  # 2 nights x 100 x 2 rooms for 3 people
    assert lines["Activities"] == 3 * 10 * 3
    assert lines["Food"] == 40 * 3 * 3
    assert b.total == sum(lines.values())
    assert b.within_budget is (b.total <= 1000)


def test_budget_flags_over_limit():
    intent = TripIntent(origin="x", days=2, travelers=1, budget_total=100)
    b = compute_budget(intent, make_draft(2, stay_price=300), transport_pp=200)
    assert b.within_budget is False and b.over_by and b.over_by > 0


def test_single_day_trip_has_no_lodging():
    intent = TripIntent(origin="x", days=1, travelers=2)
    b = compute_budget(intent, make_draft(1, stay_price=500), transport_pp=None)
    assert next(line for line in b.lines if line.label == "Stay").amount == 0
    assert all(not line.label.startswith("Getting there") for line in b.lines)


def _opt(name, total, limit, interest, hours=2.0, dist=100.0):
    intent = TripIntent(origin="x", days=2, budget_total=limit)
    return TripOption(
        id=name,
        destination=name,
        distance_km=dist,
        travel_hours=hours,
        draft=make_draft(2, interest=interest),
        budget=compute_budget(intent, make_draft(2), 0).model_copy(update={"total": total}),
    )


def test_ranking_prefers_fit_over_over_budget():
    intent = TripIntent(origin="x", days=2, budget_total=1000, max_travel_hours=4)
    a = _opt("fits", 900, 1000, 7)
    b = _opt("pricey", 1800, 1000, 10)
    ranked = rank_options(intent, [b, a])
    assert [o.id for o in ranked] == ["fits", "pricey"]
    assert [o.rank for o in ranked] == [1, 2]


def test_feasibility_filters(make_deps):
    deps = make_deps(None)
    intent = TripIntent(
        origin="x",
        days=3,
        travelers=2,
        budget_total=500,
        max_travel_hours=2,
        transport_modes=["car"],
    )
    ok = Candidate(
        proposal=proposals("A", cost=50, daily=50).candidates[0], distance_km=50, travel_hours=1
    )
    far = ok.model_copy(update={"travel_hours": 5})
    pricey = Candidate(proposal=proposals("B", cost=400, daily=400).candidates[0], travel_hours=1)
    assert cand.feasible(deps, intent, ok)[0]
    assert not cand.feasible(deps, intent, far)[0]
    assert not cand.feasible(deps, intent, pricey)[0]


def test_missing_essentials():
    assert TripIntent(origin="x").missing_essentials()  # no days
    assert TripIntent(days=3).missing_essentials()  # discover without origin
    assert TripIntent(days=3, destinations=["Paris"]).missing_essentials() is None
    assert TripIntent(days=3, origin="x").mode == "discover"
    assert TripIntent(days=3, destinations=["a", "b"]).mode == "compare"


def test_country_aliases_and_nearest_tiebreak():
    santa_cruz = [
        {
            "name": "Santa Cruz",
            "country": "Bolivia",
            "admin1": "Santa Cruz",
            "latitude": -17.8,
            "longitude": -63.2,
            "population": 1_500_000,
        },
        {
            "name": "Santa Cruz",
            "country": "United States",
            "admin1": "California",
            "latitude": 36.97,
            "longitude": -122.03,
            "population": 62_000,
        },
    ]
    # "USA" must match "United States" even though Bolivia is far more populous
    assert pick_best_place(santa_cruz, ["USA"])["country"] == "United States"
    # no usable hint: nearest to the origin wins over population
    assert pick_best_place(santa_cruz, [""], near=(37.34, -121.89))["country"] == "United States"
    assert pick_best_place(santa_cruz, [""])["country"] == "Bolivia"


def test_budget_picks_stay_by_style():
    from app.schemas.trip import Stay

    intent = TripIntent(origin="x", days=3, travelers=2, budget_total=5000)
    draft = make_draft(3)
    draft.stays = [
        Stay(name="Mid", area="a", price_per_night=150),
        Stay(name="Cheap", area="a", price_per_night=60),
        Stay(name="Posh", area="a", price_per_night=400),
    ]
    stay_line = lambda style: compute_budget(intent, draft, 0, style).lines[1].note  # noqa: E731
    assert "Cheap" in stay_line("Budget saver")
    assert "Posh" in stay_line("Experience-rich")
    assert "Mid" in stay_line("Best overall")


def test_intent_bounds_and_destination_cap():
    import pytest
    from pydantic import ValidationError

    for bad in ({"travelers": 0}, {"days": 0}, {"days": 365}, {"budget_total": 0}):
        with pytest.raises(ValidationError):
            TripIntent(**bad)
    many = TripIntent(destinations=[f"Town {i}" for i in range(40)])
    assert len(many.destinations) == 6


def test_llm_call_budget_is_enforced():
    import asyncio
    from types import SimpleNamespace

    import pytest
    from app.llm import AnthropicLLM, LLMError, start_trace
    from app.schemas.trip import CandidateList

    usage = SimpleNamespace(input_tokens=1, output_tokens=1)
    block = SimpleNamespace(type="tool_use", input={"candidates": []})
    resp = SimpleNamespace(content=[block], usage=usage, stop_reason="tool_use")

    async def create(**kw):
        return resp

    llm = AnthropicLLM.__new__(AnthropicLLM)
    llm.model = "m"
    llm.pinned = False
    llm.client = SimpleNamespace(messages=SimpleNamespace(create=create))
    from app.core.config import get_settings

    limit = get_settings().max_llm_calls_per_request
    start_trace()

    async def go():
        for _ in range(limit):
            await llm.structured(stage="s", system="", user="u", schema=CandidateList)
        with pytest.raises(LLMError):
            await llm.structured(stage="s", system="", user="u", schema=CandidateList)

    asyncio.run(go())


def test_tool_input_coercion_repairs_wrapper_and_stringified_lists():
    from app.llm import coerce_tool_input
    from app.schemas.trip import CandidateList

    inner = {"candidates": []}
    assert coerce_tool_input(CandidateList, {"result": inner}) == inner
    assert coerce_tool_input(CandidateList, {"candidates": "[]"}) == inner
    assert coerce_tool_input(CandidateList, inner) == inner  # untouched when already right


def test_coercion_wraps_a_lone_string_in_a_list():
    from app.llm import coerce_tool_input
    from app.schemas.trip import OptionDraft

    out = coerce_tool_input(OptionDraft, {"tips": "Book early", "title": "x"})
    assert out["tips"] == ["Book early"] and out["title"] == "x"


def test_light_stages_use_the_fast_model_and_cost_is_per_model():
    from app.core.config import get_settings
    from app.llm import AnthropicLLM, CallRecord, RunTrace
    from app.observability import record_run

    st = get_settings()
    llm = AnthropicLLM.__new__(AnthropicLLM)
    llm.model, llm.pinned = "claude-sonnet-5-5", False
    assert llm.model_for("parse_intent") == st.fast_model
    assert llm.model_for("build_option") == "claude-sonnet-5-5"
    assert llm.model_for("propose_candidates") == "claude-sonnet-5-5"
    llm.pinned = True
    assert llm.model_for("parse_intent") == "claude-sonnet-5-5"

    trace = RunTrace(
        calls=[
            CallRecord("parse_intent", 1, 1_000_000, 0, True, "claude-haiku-5-5"),
            CallRecord("build_option", 1, 1_000_000, 1_000_000, True, "claude-sonnet-5-5"),
        ]
    )
    assert record_run("r", "completed", trace, 1.0, "x")["estimated_cost_usd"] == 12.1
