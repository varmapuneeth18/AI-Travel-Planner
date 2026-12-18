from __future__ import annotations

from datetime import date

from app.pipeline.deps import Deps
from app.schemas.trip import TripIntent

SYSTEM = """You turn a traveler's free-text request into a structured trip brief.
Rules:
- Extract only what the user said or clearly implies; never invent an origin, budget or dates.
- `destinations`: only places the user named as candidates. If they ask "where should I go",
  leave it empty.
- `budget_total` is the TOTAL for the whole group. If the user gives a per-person budget,
  multiply by travelers. Detect the currency (default USD).
- "within 3 hours" means max_travel_hours=3; "within 200 miles" means max_distance_km=322.
- transport_modes: only if the user restricts how they travel (e.g. "I have a car" -> ["car"]).
- If days is missing, or the origin is missing for an open-ended request, set
  clarifying_question to ONE short friendly question. Otherwise leave it null.
- Today is {today}."""


async def parse_intent(deps: Deps, message: str, history: str = "") -> TripIntent:
    user = f"Conversation so far:\n{history}\n\nLatest message:\n{message}" if history else message
    return await deps.llm.structured(
        stage="parse_intent",
        system=SYSTEM.format(today=date.today().isoformat()),
        user=user,
        schema=TripIntent,
        max_tokens=1500,
    )
