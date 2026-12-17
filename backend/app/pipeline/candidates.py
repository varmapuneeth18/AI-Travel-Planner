from __future__ import annotations

import asyncio
import math

from app.pipeline.deps import Deps
from app.schemas.trip import Candidate, CandidateList, CandidateProposal, TripIntent
from app.tools.geo import estimate_travel_hours, haversine_km
from app.tools.weather import resolve_window

SYSTEM = """You are a well-travelled trip scout. Propose destinations for this traveler.
Costs must be realistic ESTIMATES in {currency}. `transport_round_trip_per_person` is the
round-trip fare/fuel share from the origin. `daily_cost_per_person` covers lodging share, food,
local transport and activities. Price it at the level THIS traveler can afford (see the
affordable per-person-per-day figure in the brief): if it is tight, assume budget stays, casual
food and free activities rather than a moderate tourist spend, and prefer places where that works. Only use transport modes the traveler allows.
Favour variety (different kinds of places) and genuine fit with their interests and constraints.
Use geocodable names (a real city/town/park gateway) with its country."""


def affordable_per_person_day(intent: TripIntent) -> float | None:
    if not (intent.budget_total and intent.days):
        return None
    return intent.budget_total / max(intent.travelers, 1) / intent.days


def _brief(intent: TripIntent) -> str:
    pp = affordable_per_person_day(intent)
    parts = [
        f"Origin: {intent.origin or 'unknown'}",
        f"Days: {intent.days}",
        f"Travelers: {intent.travelers}",
        f"Budget total ({intent.budget_currency}): {intent.budget_total or 'not stated'}",
        f"Affordable all-in per person per day ({intent.budget_currency}): "
        f"{f'{pp:.0f}' if pp else 'not constrained'}",
        f"Max distance km: {intent.max_distance_km or 'none'}",
        f"Max one-way hours: {intent.max_travel_hours or 'none'}",
        f"Allowed transport: {', '.join(intent.transport_modes) or 'any'}",
        f"Interests: {', '.join(intent.interests) or 'general sightseeing'}",
        f"Pace: {intent.pace}",
        f"Constraints: {', '.join(intent.constraints) or 'none'}",
        f"When: {intent.start_date or intent.travel_month or 'flexible'}",
    ]
    return "\n".join(parts)


async def propose(deps: Deps, intent: TripIntent) -> list[CandidateProposal]:
    if intent.mode == "discover":
        task = f"Propose {deps.settings.candidate_pool} distinct destinations that fit."
    else:
        task = "Evaluate exactly these destinations (one entry each, same order): " + "; ".join(
            intent.destinations
        )
    result = await deps.llm.structured(
        stage="propose_candidates",
        system=SYSTEM.format(currency=intent.budget_currency),
        user=f"{_brief(intent)}\n\n{task}",
        schema=CandidateList,
        max_tokens=3000,
    )
    return result.candidates


async def enrich(
    deps: Deps, intent: TripIntent, proposals: list[CandidateProposal]
) -> list[Candidate]:
    """Attach coordinates, real distance/travel time, weather and web snippets."""
    tools = deps.tools
    origin = await tools.geocode(intent.origin, "") if intent.origin else None
    # With a range limit, ambiguous names (Santa Cruz, Paris...) should resolve near the origin.
    limited = bool(intent.max_distance_km or intent.max_travel_hours)
    near = (origin.lat, origin.lon) if origin and limited else None
    window = resolve_window(intent.start_date, intent.travel_month, intent.days or 1)

    async def one(p: CandidateProposal) -> Candidate:
        cand = Candidate(proposal=p)
        place = await tools.geocode(p.name, p.country, near=near)
        snippets_task = tools.search(f"best things to do in {p.name} {p.country}", 4)
        if place:
            cand.lat, cand.lon = place.lat, place.lon
        weather_task = (
            tools.weather(place.lat, place.lon, window) if place and window else asyncio.sleep(0)
        )
        snippets, weather = await asyncio.gather(snippets_task, weather_task)
        cand.search_snippets = snippets or []
        cand.weather = weather or None
        if place and origin:
            straight = haversine_km(origin.lat, origin.lon, place.lat, place.lon)
            cand.distance_km = round(straight, 1)
            mode = p.best_transport
            if mode in ("car", "bus"):
                route = await tools.route(origin.lat, origin.lon, place.lat, place.lon)
                if route:
                    cand.distance_km = round(route[0], 1)
                    cand.travel_hours = round(route[1], 1)
                    cand.travel_hours_source = "osrm"
            if cand.travel_hours is None:
                cand.travel_hours = round(estimate_travel_hours(straight, mode), 1)
                cand.travel_hours_source = "estimate"
        return cand

    return list(await asyncio.gather(*(one(p) for p in proposals)))


def feasible(deps: Deps, intent: TripIntent, cand: Candidate) -> tuple[bool, str]:
    """Hard filters. Named destinations are never dropped, only warned about (see builder)."""
    p = cand.proposal
    if intent.transport_modes and p.best_transport not in intent.transport_modes:
        return False, f"needs {p.best_transport}, which you ruled out"
    if (
        intent.max_distance_km
        and cand.distance_km
        and cand.distance_km > intent.max_distance_km * 1.1
    ):
        return (
            False,
            f"{cand.distance_km:.0f} km exceeds your {intent.max_distance_km:.0f} km limit",
        )
    if (
        intent.max_travel_hours
        and cand.travel_hours
        and cand.travel_hours > intent.max_travel_hours * 1.1
    ):
        return (
            False,
            f"{cand.travel_hours:.1f} h exceeds your {intent.max_travel_hours:.1f} h limit",
        )
    if intent.budget_total and intent.days:
        transport = p.transport_round_trip_per_person if intent.origin else 0
        floor = (transport + p.daily_cost_per_person * intent.days) * intent.travelers
        if floor > intent.budget_total * 1.25:
            return False, "estimated cost is well above your budget"
    return True, ""


def preselect(
    deps: Deps, intent: TripIntent, cands: list[Candidate]
) -> tuple[list[Candidate], list[str]]:
    notes: list[str] = []
    if intent.mode != "discover":
        for c in cands:
            ok, why = feasible(deps, intent, c)
            if not ok:
                notes.append(f"{c.proposal.name}: {why} (kept because you asked for it).")
        return cands[: deps.settings.max_destinations], notes
    kept = []
    for c in cands:
        ok, why = feasible(deps, intent, c)
        if ok:
            kept.append(c)
        else:
            notes.append(f"Skipped {c.proposal.name}: {why}.")
    kept.sort(key=lambda c: -c.proposal.interest_match)
    return kept[: deps.settings.max_options], notes


def round_up(x: float) -> int:
    return int(math.ceil(x))
