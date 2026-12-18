from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

Transport = Literal["car", "train", "bus", "flight"]


class TripIntent(BaseModel):
    """Everything we understood from the traveler's free-text request."""

    origin: str | None = Field(None, description="Where the trip starts, e.g. 'San Jose, CA'")
    destinations: list[str] = Field(
        default_factory=list,
        description="Specific places the user named. Empty if they want suggestions.",
    )
    days: int | None = Field(
        None, ge=1, le=30, description="Trip length in days; null if not stated"
    )
    start_date: str | None = Field(None, description="ISO date YYYY-MM-DD if stated")
    travel_month: str | None = Field(None, description="Month name if only a month is known")
    travelers: int = Field(1, ge=1, le=20, description="Number of people travelling")
    budget_total: float | None = Field(
        None, gt=0, description="TOTAL budget for the whole group (convert per-person budgets)"
    )
    budget_currency: str = "USD"
    max_distance_km: float | None = Field(None, gt=0, description="Farthest the user will travel")
    max_travel_hours: float | None = Field(None, gt=0, description="Longest one-way trip in hours")
    transport_modes: list[Transport] = Field(
        default_factory=list, description="Allowed modes; empty means any"
    )
    interests: list[str] = Field(default_factory=list)
    pace: Literal["relaxed", "balanced", "packed"] = "balanced"
    constraints: list[str] = Field(
        default_factory=list, description="Dietary, kids, accessibility, must-avoid, etc."
    )
    clarifying_question: str | None = Field(
        None, description="One short question if something essential is missing"
    )

    @field_validator("destinations")
    @classmethod
    def _cap_destinations(cls, v: list[str]) -> list[str]:
        """Dedupe and cap so one message can't fan out into many paid LLM calls."""
        seen: dict[str, str] = {}
        for name in v:
            if name.strip():
                seen.setdefault(name.strip().lower(), name.strip())
        return list(seen.values())[:6]

    @property
    def mode(self) -> Literal["discover", "compare", "single_place"]:
        if not self.destinations:
            return "discover"
        return "single_place" if len(self.destinations) == 1 else "compare"

    def missing_essentials(self) -> str | None:
        """Return a question to ask the user, or None if we can proceed."""
        if self.days is None:
            return self.clarifying_question or "How many days do you have for this trip?"
        if self.mode == "discover" and not self.origin:
            return self.clarifying_question or (
                "Where will you be starting from? I need it to find places within your range."
            )
        return None


class CandidateProposal(BaseModel):
    name: str = Field(description="City/town/region name, geocodable, e.g. 'Santa Cruz'")
    country: str
    why: str = Field(description="One sentence on why it fits this traveler")
    best_transport: Transport
    transport_round_trip_per_person: float = Field(
        ge=0, description="Estimated round-trip transport cost per person in the budget currency"
    )
    daily_cost_per_person: float = Field(
        ge=0, description="Estimated lodging+food+local transport+activities per person per day"
    )
    interest_match: int = Field(ge=0, le=10)


class CandidateList(BaseModel):
    candidates: list[CandidateProposal]


class Candidate(BaseModel):
    """A proposal enriched with real geography and weather data."""

    proposal: CandidateProposal
    lat: float | None = None
    lon: float | None = None
    distance_km: float | None = None
    travel_hours: float | None = None
    travel_hours_source: Literal["osrm", "estimate", "unknown"] = "unknown"
    weather: WeatherSummary | None = None
    search_snippets: list[dict[str, str]] = Field(default_factory=list)


class WeatherSummary(BaseModel):
    basis: Literal["forecast", "last_year_same_dates", "unknown"] = "unknown"
    avg_high_c: float | None = None
    avg_low_c: float | None = None
    rainy_days: int | None = None
    days_sampled: int = 0
    note: str = ""


Candidate.model_rebuild()


class Activity(BaseModel):
    name: str
    description: str
    area: str = ""
    est_cost_per_person: float = Field(0, ge=0, description="0 if free")
    kind: str = Field("sight", description="sight, food, outdoor, culture, nightlife, relax, ...")


class DayPlan(BaseModel):
    day: int
    theme: str
    morning: list[Activity] = Field(default_factory=list)
    afternoon: list[Activity] = Field(default_factory=list)
    evening: list[Activity] = Field(default_factory=list)
    meals: list[str] = Field(default_factory=list, description="Specific food ideas for the day")
    local_transport_note: str = ""


class Stay(BaseModel):
    name: str
    area: str
    price_per_night: float = Field(
        ge=0, description="Per room per night, budget currency (estimate)"
    )
    why: str = ""


class OptionDraft(BaseModel):
    """What the LLM writes for one option (money fields are summed by code, not the LLM)."""

    title: str
    tagline: str
    summary: str
    interest_match: int = Field(ge=0, le=10)
    days: list[DayPlan]
    stays: list[Stay] = Field(min_length=1)
    food_per_person_per_day: float = Field(ge=0)
    local_transport_per_person_per_day: float = Field(ge=0)
    getting_there: str = ""
    tips: list[str] = Field(default_factory=list)
    packing: list[str] = Field(default_factory=list)


class BudgetLine(BaseModel):
    label: str
    amount: float
    note: str = ""


class Budget(BaseModel):
    currency: str
    lines: list[BudgetLine]
    total: float
    budget_limit: float | None = None
    within_budget: bool | None = None
    over_by: float | None = None
    price_confidence: Literal["estimate"] = "estimate"


class ScoreBreakdown(BaseModel):
    interest: float
    budget: float
    distance: float
    weather: float


class TripOption(BaseModel):
    id: str
    rank: int = 0
    score: float = 0
    score_breakdown: ScoreBreakdown | None = None
    destination: str
    country: str = ""
    style: str = ""
    why_it_fits: str = ""
    lat: float | None = None
    lon: float | None = None
    distance_km: float | None = None
    travel_hours: float | None = None
    travel_mode: Transport | None = None
    weather: WeatherSummary | None = None
    draft: OptionDraft
    budget: Budget
    sources: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    candidate: Candidate | None = None  # kept so follow-ups can rebuild without re-searching
