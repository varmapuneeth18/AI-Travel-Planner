from __future__ import annotations

from app.schemas.trip import TripIntent, TripOption


def money(amount: float, currency: str) -> str:
    return f"{amount:,.0f} {currency}"


def compose_message(intent: TripIntent, options: list[TripOption], notes: list[str]) -> str:
    if not options:
        extra = " ".join(notes[:3])
        return (
            "I couldn't find options that satisfy all of that. "
            + (extra + " " if extra else "")
            + "Try loosening the distance, budget or travel-mode limits."
        )
    lines = []
    if intent.mode == "single_place":
        lines.append(
            f"Here are {len(options)} ways to spend {intent.days} days in {options[0].destination}, "
            "best match first:"
        )
    else:
        lines.append(f"Here are {len(options)} options for {intent.days} days, best match first:")
    for o in options:
        status = ""
        if o.budget.within_budget is True:
            status = " (within budget)"
        elif o.budget.within_budget is False:
            status = f" (over budget by {money(o.budget.over_by or 0, o.budget.currency)})"
        label = o.destination if intent.mode != "single_place" else o.style
        lines.append(f"{o.rank}. {label} — ~{money(o.budget.total, o.budget.currency)}{status}")
    lines.append(
        "All prices are estimates until live pricing is connected. "
        "Ask me to make something cheaper, add more of something, or swap a day."
    )
    return "\n".join(lines)
