from __future__ import annotations

from app.schemas.trip import ScoreBreakdown, TripIntent, TripOption

WEIGHTS = {"interest": 0.40, "budget": 0.30, "distance": 0.15, "weather": 0.15}


def budget_fit(option: TripOption) -> float:
    b = option.budget
    if not b.budget_limit:
        return 0.7  # no budget stated: neutral
    if b.total <= b.budget_limit:
        return 1.0 if b.total >= 0.5 * b.budget_limit else 0.85
    over = (b.total - b.budget_limit) / b.budget_limit
    return max(0.0, 1.0 - over * 2)


def distance_fit(intent: TripIntent, option: TripOption) -> float:
    if option.distance_km is None:
        return 0.7
    if intent.max_distance_km:
        return max(0.0, 1.0 - 0.5 * option.distance_km / intent.max_distance_km)
    if intent.max_travel_hours and option.travel_hours is not None:
        return max(0.0, 1.0 - 0.5 * option.travel_hours / intent.max_travel_hours)
    return 0.8 if option.travel_hours is None else max(0.4, 1.0 - option.travel_hours / 30)


def weather_fit(option: TripOption) -> float:
    w = option.weather
    if not w or w.avg_high_c is None or not w.days_sampled:
        return 0.7
    rain = (w.rainy_days or 0) / w.days_sampled
    temp_pen = 0.0
    if w.avg_high_c > 33:
        temp_pen = min(0.4, (w.avg_high_c - 33) * 0.05)
    elif w.avg_high_c < 8:
        temp_pen = min(0.4, (8 - w.avg_high_c) * 0.04)
    return max(0.0, 1.0 - 0.6 * rain - temp_pen)


def rank_options(intent: TripIntent, options: list[TripOption]) -> list[TripOption]:
    for o in options:
        parts = ScoreBreakdown(
            interest=o.draft.interest_match / 10,
            budget=budget_fit(o),
            distance=distance_fit(intent, o) if intent.mode != "single_place" else 1.0,
            weather=weather_fit(o),
        )
        o.score_breakdown = parts
        o.score = round(
            100 * sum(WEIGHTS[k] * getattr(parts, k) for k in WEIGHTS),
            1,
        )
    options.sort(key=lambda o: -o.score)
    for i, o in enumerate(options, start=1):
        o.rank = i
    return options
