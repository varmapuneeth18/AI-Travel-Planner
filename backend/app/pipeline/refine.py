from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from app.pipeline.builder import STYLES, build_option, compute_budget
from app.pipeline.deps import Deps
from app.pipeline.messages import compose_message
from app.pipeline.ranking import rank_options
from app.schemas.trip import Candidate, CandidateProposal, TripIntent, TripOption

SEARCH_FIELDS = (
    "origin",
    "destinations",
    "max_distance_km",
    "max_travel_hours",
    "transport_modes",
    "start_date",
    "travel_month",
)


class RefineDecision(BaseModel):
    intent: TripIntent = Field(description="The FULL brief after applying the user's change")
    target_option_id: str | None = Field(
        None, description="Option id if the change is about one option only"
    )
    instruction: str = Field(description="The change, restated for the trip writer")
    start_over: bool = Field(False, description="True if this is a brand new trip request")
    research: bool = Field(
        False,
        description="True if the change needs NEW places (e.g. 'somewhere warmer', 'closer', "
        "'a beach instead'), not just rewriting the current plans",
    )


SYSTEM = """The traveler already has trip options and is now sending a follow-up.
Return the updated full brief (copy unchanged fields from the current brief), the change as an
instruction, and which single option it targets if it clearly names one (by destination, style or
position); otherwise null. Examples: "cheaper" -> lower budget_total ~25% if one is set and say so
in the instruction; "more food" -> add 'food' to interests; "make it 5 days" -> days=5;
"what about somewhere warmer" -> keep brief, instruction asks for warmer picks, set
destinations empty and research=true (research=true whenever new places are needed; false when
the existing places just need a different plan, budget, pace or focus).
If it is an unrelated new trip, set start_over=true."""


def option_summary(o: TripOption) -> str:
    return f"id={o.id} | {o.destination} | style={o.style or '-'} | total={o.budget.total:.0f} | rank={o.rank}"


async def decide(
    deps: Deps, intent: TripIntent, options: list[TripOption], message: str
) -> RefineDecision:
    user = (
        f"Current brief:\n{intent.model_dump_json()}\n\nOptions:\n"
        + "\n".join(option_summary(o) for o in options)
        + f"\n\nFollow-up: {message}"
    )
    return await deps.llm.structured(
        stage="refine_decide", system=SYSTEM, user=user, schema=RefineDecision, max_tokens=1500
    )


def search_changed(old: TripIntent, new: TripIntent) -> bool:
    return any(getattr(old, f) != getattr(new, f) for f in SEARCH_FIELDS)


def resolve_target(options: list[TripOption], target: str | None) -> str | None:
    """Map the model's target to a real option id (exact id, then destination/style match)."""
    if not target:
        return None
    t = target.strip().lower()
    for o in options:
        if o.id.lower() == t:
            return o.id
    hits = [o for o in options if t in o.destination.lower() or o.destination.lower() in t]
    if len({o.destination for o in hits}) == 1 and len(hits) == 1:
        return hits[0].id
    return None


def transport_pp_of(intent: TripIntent, o: TripOption) -> float | None:
    if not intent.origin:
        return None
    return _candidate_of(o, intent.travelers).proposal.transport_round_trip_per_person


def _candidate_of(o: TripOption, travelers: int = 1) -> Candidate:
    if o.candidate:
        return o.candidate
    # The budget line holds the whole group's fare; the candidate wants it per person.
    group_fare = next(
        (line.amount for line in o.budget.lines if line.label.startswith("Getting there")), 0.0
    )
    transport_pp = group_fare / max(travelers, 1)
    return Candidate(
        proposal=CandidateProposal(
            name=o.destination,
            country=o.country,
            why=o.why_it_fits,
            best_transport=o.travel_mode or "car",
            transport_round_trip_per_person=transport_pp,
            daily_cost_per_person=0,
            interest_match=o.draft.interest_match,
        ),
        lat=o.lat,
        lon=o.lon,
        distance_km=o.distance_km,
        travel_hours=o.travel_hours,
        weather=o.weather,
    )


async def rebuild(
    deps: Deps, intent: TripIntent, options: list[TripOption], instruction: str, target: str | None
) -> tuple[list[TripOption], str]:
    async def one(o: TripOption) -> TripOption:
        if target and o.id != target:
            # Untouched plan, but its budget must reflect the (possibly changed) brief.
            o.budget = compute_budget(intent, o.draft, transport_pp_of(intent, o), o.style or None)
            return o
        style = next((s for s in STYLES if s[0] == o.style), None)
        try:
            return await build_option(
                deps,
                intent,
                _candidate_of(o, intent.travelers),
                style,
                option_id=o.id,
                instruction=instruction,
                previous=o.draft,
            )
        except Exception:
            o.warnings.append(
                "Couldn't apply your change to this option; showing the previous version."
            )
            return o

    target = resolve_target(options, target)
    updated = list(await asyncio.gather(*(one(o) for o in options)))
    ranked = rank_options(intent, updated)
    return ranked, compose_message(intent, ranked, [])
