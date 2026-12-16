from __future__ import annotations

import asyncio
import math
import re

from app.pipeline.deps import Deps
from app.schemas.trip import (
    Budget,
    BudgetLine,
    Candidate,
    OptionDraft,
    TripIntent,
    TripOption,
)

MAX_ATTEMPTS = 3

STYLES = [
    (
        "Best overall",
        "A balanced mix that hits the traveler's stated interests at a comfortable level.",
    ),
    (
        "Budget saver",
        "Minimise cost: free/cheap sights, local food, modest stays, public transport.",
    ),
    (
        "Experience-rich",
        "Spend the budget on signature experiences and standout meals; fewer, better things.",
    ),
]

SYSTEM = """You write one concrete, realistic trip plan. Be specific: name real places, areas and
dishes. All prices are ESTIMATES per person in {currency} (stays are per room per night).
Rules:
- Exactly {days} day entries, numbered 1..{days}. Day 1 includes arrival, the last day departure.
- Respect pace ({pace}): relaxed = 1-2 things per half-day, packed = 3.
- Respect interests, constraints and weather. Put outdoor items on drier days when the weather
  note shows rain; add indoor backups.
- Keep travel time between a day's items sensible; cluster by area.
- Give 2-3 stays at different price levels, cheapest first.
- Do NOT add up totals; the system computes them. Be honest, never invent opening hours."""


def rooms_needed(travelers: int) -> int:
    return max(1, math.ceil(travelers / 2))


def compute_budget(intent: TripIntent, draft: OptionDraft, transport_pp: float | None) -> Budget:
    days = intent.days or len(draft.days)
    nights = max(days - 1, 0)
    t = intent.travelers
    stay = draft.stays[min(1, len(draft.stays) - 1)]  # mid-range pick when several are offered
    activities = (
        sum(
            a.est_cost_per_person
            for d in draft.days
            for a in (*d.morning, *d.afternoon, *d.evening)
        )
        * t
    )
    lines = [
        BudgetLine(
            label="Stay",
            amount=round(stay.price_per_night * nights * rooms_needed(t), 2),
            note=f"{nights} night(s) at ~{stay.price_per_night:.0f}/room ({stay.name})",
        ),
        BudgetLine(label="Food", amount=round(draft.food_per_person_per_day * days * t, 2)),
        BudgetLine(label="Activities", amount=round(activities, 2)),
        BudgetLine(
            label="Local transport",
            amount=round(draft.local_transport_per_person_per_day * days * t, 2),
        ),
    ]
    if transport_pp is not None:
        lines.insert(
            0,
            BudgetLine(label="Getting there (round trip)", amount=round(transport_pp * t, 2)),
        )
    total = round(sum(line.amount for line in lines), 2)
    limit = intent.budget_total
    return Budget(
        currency=intent.budget_currency,
        lines=lines,
        total=total,
        budget_limit=limit,
        within_budget=None if limit is None else total <= limit,
        over_by=None if limit is None or total <= limit else round(total - limit, 2),
    )


def _context(cand: Candidate) -> str:
    p = cand.proposal
    bits = [f"Destination: {p.name}, {p.country}", f"Why it was shortlisted: {p.why}"]
    if cand.distance_km is not None:
        bits.append(
            f"From origin: {cand.distance_km:.0f} km, ~{cand.travel_hours:.1f} h by {p.best_transport}"
            f" ({cand.travel_hours_source})"
        )
    if cand.weather:
        bits.append(f"Weather: {cand.weather.note}")
    if cand.search_snippets:
        bits.append("Web snippets (may be noisy, verify against your own knowledge):")
        bits += [f"- {s['title']}: {s['snippet'][:200]}" for s in cand.search_snippets[:4]]
    return "\n".join(bits)


async def build_option(
    deps: Deps,
    intent: TripIntent,
    cand: Candidate,
    style: tuple[str, str] | None,
    *,
    option_id: str,
    instruction: str = "",
    previous: OptionDraft | None = None,
) -> TripOption:
    from app.pipeline.candidates import _brief  # local import avoids a cycle

    p = cand.proposal
    transport_pp: float | None = p.transport_round_trip_per_person if intent.origin else None
    feedback = ""
    draft: OptionDraft | None = None
    budget: Budget | None = None
    best: tuple[OptionDraft, Budget] | None = None
    for _ in range(MAX_ATTEMPTS):
        parts = [_brief(intent), "", _context(cand)]
        if style:
            parts.append(f"Style for this option: {style[0]} — {style[1]}")
        if previous is not None:
            parts.append(
                "Current version of this plan (keep what still works):\n"
                + previous.model_dump_json(exclude_none=True)
            )
        if instruction:
            parts.append(f"Traveler's change request: {instruction}")
        if intent.budget_total and intent.days:
            left = intent.budget_total - (transport_pp or 0) * intent.travelers
            per = left / max(intent.travelers, 1) / intent.days
            parts.append(
                f"Budget guidance: after travel, about {left:.0f} {intent.budget_currency} remain "
                f"for the whole group, i.e. ~{per:.0f} per person per day for stay, food, "
                f"activities and local transport. Aim for ~90% of that; use free/cheap options "
                f"and budget stays where needed."
            )
        if feedback:
            parts.append(feedback)
        if transport_pp is None and intent.origin is None:
            parts.append("No origin was given, so omit transport cost (leave it null).")
        draft = await deps.llm.structured(
            stage="build_option",
            system=SYSTEM.format(
                currency=intent.budget_currency,
                days=intent.days,
                pace=intent.pace,
            ),
            user="\n".join(parts),
            schema=OptionDraft,
        )
        budget = compute_budget(intent, draft, transport_pp)
        if best is None or budget.total < best[1].total:
            best = (draft, budget)
        if budget.within_budget is not False:
            break
        lines = "; ".join(f"{line.label} {line.amount:.0f}" for line in budget.lines)
        feedback = (
            f"Your last draft cost {budget.total:.0f} {budget.currency} ({lines}) but the limit is "
            f"{budget.budget_limit:.0f}: cut at least {budget.over_by:.0f}. Rewrite with a cheaper "
            "stay, simpler meals and more free activities, keeping the same destination."
        )
    assert best is not None
    draft, budget = best  # cheapest attempt, which is the one that fits if any did
    assert draft is not None and budget is not None

    warnings: list[str] = []
    if budget.within_budget is False:
        warnings.append(
            f"Estimated cost is {budget.over_by:.0f} {budget.currency} over your budget."
        )
    if transport_pp is None and intent.origin is None:
        warnings.append("No starting point given, so travel cost is not included.")
    if intent.origin and cand.distance_km is None:
        warnings.append("Couldn't verify distance from your starting point; check travel time.")
    if cand.travel_hours_source == "estimate":
        warnings.append("Travel time is a rough estimate, not routed data.")
    sources = [s["url"] for s in cand.search_snippets if s.get("url")]
    return TripOption(
        id=option_id,
        destination=p.name,
        country=p.country,
        style=style[0] if style else "",
        why_it_fits=p.why,
        lat=cand.lat,
        lon=cand.lon,
        distance_km=cand.distance_km,
        travel_hours=cand.travel_hours,
        travel_mode=p.best_transport,
        weather=cand.weather,
        draft=draft,
        budget=budget,
        sources=sources[:4],
        warnings=warnings,
        candidate=cand,
    )


async def build_options(deps: Deps, intent: TripIntent, cands: list[Candidate]) -> list[TripOption]:
    slug = lambda s: re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")  # noqa: E731
    if intent.mode == "single_place" and cands:
        cand = cands[0]
        tasks = [
            build_option(
                deps, intent, cand, style, option_id=f"{slug(cand.proposal.name)}-{slug(style[0])}"
            )
            for style in STYLES
        ]
    else:
        tasks = [
            build_option(deps, intent, c, None, option_id=slug(c.proposal.name)) for c in cands
        ]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    return [r for r in results if isinstance(r, TripOption)]
