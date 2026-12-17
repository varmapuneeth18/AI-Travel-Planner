from __future__ import annotations

import pytest
from app.pipeline.graph import PState, run_graph
from app.pipeline.refine import RefineDecision
from app.schemas.chat import ChatRequest
from app.schemas.trip import TripIntent
from app.service import handle_turn
from app.store import SessionStore

from tests.conftest import FakeLLM, make_draft, proposals

pytestmark = pytest.mark.asyncio


def llm_for(intent: TripIntent, names=("Santa Cruz", "Monterey", "Lake Tahoe"), **extra):
    script = {
        "TripIntent": lambda u: intent,
        "CandidateList": lambda u: proposals(*names),
        "OptionDraft": lambda u: make_draft(intent.days or 2),
        **extra,
    }
    return FakeLLM(**script)


async def test_discover_returns_ranked_options(make_deps, intent_discover):
    deps = make_deps(llm_for(intent_discover))
    state = await run_graph(deps, PState(message="3 days, beach and food, within 4h of San Jose"))
    options = state["options"]
    assert [o.rank for o in options] == [1, 2, 3]
    assert {o.destination for o in options} == {"Santa Cruz", "Monterey", "Lake Tahoe"}
    assert all(o.budget.currency == "USD" and o.budget.total > 0 for o in options)
    assert options[0].score >= options[-1].score
    assert "3 days" in state["assistant_message"]


async def test_missing_days_asks_a_question(make_deps):
    intent = TripIntent(origin="San Jose, CA", clarifying_question="How many days?")
    deps = make_deps(llm_for(intent))
    state = await run_graph(deps, PState(message="somewhere fun"))
    assert state["needs_clarification"] and state["assistant_message"] == "How many days?"
    assert not state.get("options")
    assert all(stage == "parse_intent" for stage, _ in deps.llm.calls)  # stopped early


async def test_single_place_gives_three_styles(make_deps):
    intent = TripIntent(origin="San Jose, CA", destinations=["Santa Cruz"], days=2, travelers=1)
    deps = make_deps(llm_for(intent, names=("Santa Cruz",)))
    state = await run_graph(deps, PState(message="2 days in Santa Cruz"))
    styles = sorted(o.style for o in state["options"])
    assert styles == ["Best overall", "Budget saver", "Experience-rich"]
    assert {o.destination for o in state["options"]} == {"Santa Cruz"}


async def test_named_destinations_are_compared_not_dropped(make_deps):
    intent = TripIntent(
        origin="San Jose, CA", destinations=["Santa Cruz", "Paris"], days=3, max_travel_hours=2
    )
    deps = make_deps(llm_for(intent, names=("Santa Cruz", "Paris")))
    state = await run_graph(deps, PState(message="Santa Cruz or Paris"))
    assert {o.destination for o in state["options"]} == {"Santa Cruz", "Paris"}


async def test_over_budget_triggers_one_rewrite(make_deps):
    intent = TripIntent(
        origin="San Jose, CA", days=2, travelers=1, budget_total=300, destinations=["Santa Cruz"]
    )
    drafts = iter([make_draft(2, stay_price=900)] + [make_draft(2, stay_price=40, act_cost=0)] * 9)
    deps = make_deps(llm_for(intent, names=("Santa Cruz",), OptionDraft=lambda u: next(drafts)))
    state = await run_graph(deps, PState(message="x"))
    build_calls = [c for c in deps.llm.calls if c[0] == "build_option"]
    assert len(build_calls) >= 4  # 3 styles + at least one rewrite
    assert any("cut at least" in prompt for _, prompt in build_calls)  # feedback was sent
    assert any(o.budget.within_budget for o in state["options"])


async def test_no_feasible_destination_explains(make_deps, intent_discover):
    intent_discover.max_travel_hours = 0.5
    deps = make_deps(llm_for(intent_discover))
    state = await run_graph(deps, PState(message="x"))
    assert state["options"] == []
    assert "couldn't find" in state["assistant_message"].lower()


async def test_one_failed_option_does_not_sink_the_rest(make_deps, intent_discover):
    count = {"n": 0}

    def draft(u):
        count["n"] += 1
        if count["n"] == 2:
            raise RuntimeError("boom")
        return make_draft(3)

    deps = make_deps(llm_for(intent_discover, OptionDraft=draft))
    state = await run_graph(deps, PState(message="x"))
    assert len(state["options"]) == 2


async def test_follow_up_refines_without_new_search(make_deps, intent_discover, tmp_path):
    store = SessionStore(tmp_path / "s.json")
    cheaper = intent_discover.model_copy(
        update={"budget_total": 1500, "interests": ["beach", "food"]}
    )
    llm = llm_for(
        intent_discover,
        RefineDecision=lambda u: RefineDecision(
            intent=cheaper, instruction="cheaper", target_option_id=None
        ),
    )
    deps = make_deps(llm)
    first = await handle_turn(deps, store, ChatRequest(message="3 days beach"), "tester-client")
    proposals_calls = sum(1 for s, _ in llm.calls if s == "propose_candidates")
    second = await handle_turn(
        deps,
        store,
        ChatRequest(message="make it cheaper", session_id=first.session_id),
        "tester-client",
    )
    assert (
        sum(1 for s, _ in llm.calls if s == "propose_candidates") == proposals_calls
    )  # no new search
    assert second.intent.budget_total == 1500
    assert sorted(o.destination for o in second.options) == sorted(
        o.destination for o in first.options
    )
    assert any("change request" in p.lower() for s, p in llm.calls if s == "build_option")


async def test_follow_up_targets_one_option(make_deps, intent_discover, tmp_path):
    store = SessionStore(tmp_path / "s.json")
    llm = llm_for(
        intent_discover,
        RefineDecision=lambda u: RefineDecision(
            intent=intent_discover, instruction="more food", target_option_id="monterey"
        ),
    )
    deps = make_deps(llm)
    first = await handle_turn(deps, store, ChatRequest(message="x"), "tester-client")
    builds_before = sum(1 for s, _ in llm.calls if s == "build_option")
    await handle_turn(
        deps,
        store,
        ChatRequest(message="more food in Monterey", session_id=first.session_id),
        "tester-client",
    )
    assert sum(1 for s, _ in llm.calls if s == "build_option") == builds_before + 1


async def test_changing_origin_reruns_search(make_deps, intent_discover, tmp_path):
    store = SessionStore(tmp_path / "s.json")
    moved = intent_discover.model_copy(update={"origin": "Monterey"})
    llm = llm_for(
        intent_discover,
        RefineDecision=lambda u: RefineDecision(intent=moved, instruction="start elsewhere"),
    )
    deps = make_deps(llm)
    first = await handle_turn(deps, store, ChatRequest(message="x"), "tester-client")
    await handle_turn(
        deps,
        store,
        ChatRequest(message="actually I start in Monterey", session_id=first.session_id),
        "tester-client",
    )
    assert sum(1 for s, _ in llm.calls if s == "propose_candidates") == 2


async def test_session_persists_and_run_is_logged(make_deps, intent_discover, tmp_path):
    store = SessionStore(tmp_path / "s.json")
    deps = make_deps(llm_for(intent_discover))
    res = await handle_turn(deps, store, ChatRequest(message="3 days beach"), "tester-client")
    reloaded = SessionStore(tmp_path / "s.json")
    assert (
        reloaded.get(res.session_id, "tester-client").options
        and reloaded.get(res.session_id, "tester-client").title == "3 days beach"
    )
    import json

    runs = json.loads((tmp_path / "runs.json").read_text())
    assert runs[-1]["run_id"] == res.run_id and runs[-1]["status"] == "completed"


async def test_keeps_cheapest_attempt_when_none_fit(make_deps):
    intent = TripIntent(
        origin="San Jose, CA", days=2, travelers=1, budget_total=50, destinations=["Santa Cruz"]
    )
    prices = iter([900, 500, 700] * 4)
    deps = make_deps(
        llm_for(
            intent,
            names=("Santa Cruz",),
            OptionDraft=lambda u: make_draft(2, stay_price=next(prices)),
        )
    )
    state = await run_graph(deps, PState(message="x"))
    # three attempts per option; each option keeps the 500/night draft, not the last (700)
    assert all(o.draft.stays[0].price_per_night == 500 for o in state["options"])
    assert all("over your budget" in " ".join(o.warnings) for o in state["options"])


async def test_start_over_clears_old_trip_before_a_clarifying_question(
    make_deps, intent_discover, tmp_path
):
    store = SessionStore(tmp_path / "s.json")
    fresh = TripIntent(clarifying_question="How many days?")  # days missing -> asks
    calls = iter([intent_discover, fresh])
    llm = llm_for(
        intent_discover,
        TripIntent=lambda u: next(calls),
        RefineDecision=lambda u: RefineDecision(
            intent=intent_discover, instruction="new", start_over=True
        ),
    )
    deps = make_deps(llm)
    first = await handle_turn(deps, store, ChatRequest(message="x"), "c1")
    second = await handle_turn(
        deps, store, ChatRequest(message="a trip to Paris", session_id=first.session_id), "c1"
    )
    assert second.needs_clarification
    saved = store.get(first.session_id, "c1")
    assert saved.intent is None and saved.options == []


async def test_research_flag_searches_again_even_if_fields_match(
    make_deps, intent_discover, tmp_path
):
    store = SessionStore(tmp_path / "s.json")
    llm = llm_for(
        intent_discover,
        RefineDecision=lambda u: RefineDecision(
            intent=intent_discover, instruction="somewhere warmer", research=True
        ),
    )
    deps = make_deps(llm)
    first = await handle_turn(deps, store, ChatRequest(message="x"), "c1")
    await handle_turn(
        deps, store, ChatRequest(message="somewhere warmer", session_id=first.session_id), "c1"
    )
    assert sum(1 for s, _ in llm.calls if s == "propose_candidates") == 2


async def test_failed_turn_leaves_no_phantom_session(make_deps, intent_discover, tmp_path):
    store = SessionStore(tmp_path / "s.json")

    def boom(u):
        raise RuntimeError("model down")

    deps = make_deps(llm_for(intent_discover, TripIntent=boom))
    with pytest.raises(RuntimeError):
        await handle_turn(deps, store, ChatRequest(message="x"), "c1")
    assert store.list("c1") == []


async def test_all_builds_failing_raises_instead_of_empty_result(make_deps, intent_discover):
    from app.llm import LLMError

    def boom(u):
        raise LLMError("bad output")

    deps = make_deps(llm_for(intent_discover, OptionDraft=boom))
    with pytest.raises(LLMError):
        await run_graph(deps, PState(message="x"))


async def test_unrelated_targets_are_ignored_and_untouched_options_get_fresh_budgets(
    make_deps, intent_discover, tmp_path
):
    from app.pipeline.refine import resolve_target

    store = SessionStore(tmp_path / "s.json")
    cheaper = intent_discover.model_copy(update={"budget_total": 120})
    llm = llm_for(
        intent_discover,
        RefineDecision=lambda u: RefineDecision(
            intent=cheaper, instruction="cheaper", target_option_id="monterey"
        ),
    )
    deps = make_deps(llm)
    first = await handle_turn(deps, store, ChatRequest(message="x"), "c1")
    second = await handle_turn(
        deps, store, ChatRequest(message="cheaper Monterey", session_id=first.session_id), "c1"
    )
    # the option that was NOT rebuilt still reports the new limit
    others = [o for o in second.options if o.id != "monterey"]
    assert others and all(o.budget.budget_limit == 120 for o in others)
    assert resolve_target(second.options, "nonexistent") is None
    assert resolve_target(second.options, "Monterey") == "monterey"


async def test_duplicate_destination_slugs_get_unique_ids(make_deps):
    intent = TripIntent(origin="San Jose, CA", days=2, travelers=1, destinations=["Paris", "Paris"])
    from app.pipeline.builder import _unique_ids

    assert _unique_ids(["paris", "paris", ""]) == ["paris", "paris-2", "option"]
    # dedupe at the schema level too
    assert intent.destinations == ["Paris"]


async def test_wrong_day_count_is_retried(make_deps):
    intent = TripIntent(origin="San Jose, CA", days=2, travelers=1, destinations=["Santa Cruz"])
    counts = iter([4, 2, 2, 2, 2, 2])
    deps = make_deps(
        llm_for(intent, names=("Santa Cruz",), OptionDraft=lambda u: make_draft(next(counts)))
    )
    state = await run_graph(deps, PState(message="x"))
    assert state["options"] and all(len(o.draft.days) == 2 for o in state["options"])
