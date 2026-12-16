# Architecture

## Request flow

1. **Parse intent** (`pipeline/intent.py`). One LLM call turns the message into a `TripIntent`
   (days, origin, named destinations, total budget + currency, max distance/hours, allowed
   transport, interests, pace, constraints). `missing_essentials()` decides whether to ask a
   question: days are always required; an origin is required only for open-ended ("where should
   I go") requests.
2. **Propose candidates** (`pipeline/candidates.py`). The LLM proposes ~8 places (discover mode),
   or evaluates the named ones (single place / compare), with *estimated* transport and daily
   costs and an interest-match score.
3. **Enrich** with real data, in parallel: geocode (Open-Meteo), road distance/time (OSRM),
   weather (Open-Meteo forecast or last year's same dates), web snippets (DuckDuckGo).
4. **Filter**. In discover mode, drop candidates that break distance, travel-time, transport-mode
   or budget limits (with a 10% / 25% tolerance); keep the best `MAX_OPTIONS` by interest match.
   Places the user *named* are never dropped, only warned about.
5. **Build options** (`pipeline/builder.py`), one concurrent LLM call per option, returning an
   `OptionDraft` (days, stays, per-person food/transport estimates). `compute_budget` then sums
   everything in code. If over budget, one rewrite is requested with the exact overage.
6. **Rank** (`pipeline/ranking.py`): `0.40·interest + 0.30·budget fit + 0.15·distance + 0.15·weather`.
   The breakdown is returned with each option.

A failure in one option's build does not fail the request; the others are returned.

## Follow-ups (`pipeline/refine.py`)

One LLM call returns the updated full brief, which option (if any) it targets, and the change as
an instruction. Then code decides the cost of honouring it:

- origin, destinations, distance/time limits, transport modes, dates changed → re-run the search;
- anything else (budget, days, interests, pace, travelers) → rebuild existing options using the
  stored candidate data (no new geocoding/search), only the targeted option if one was named;
- "start over" → treated as a new request.

## Data contracts

LLM calls use forced tool use with the pydantic JSON schema, then validate. An invalid answer
gets one repair attempt that quotes the validation error. `schemas/trip.py` is the single
definition used for the LLM contract, persistence and API responses.

## Observability

Each request records per-stage latency, token counts, validation failures and an estimated cost
to `logs/runs.json` (`observability.py`). `dashboard/app.py` visualises it. The cost uses the
`PRICE_*` env vars, so set them to your model's pricing.

## Known limits

- Flight/hotel/activity prices are model estimates (labelled). Adding a priced-data provider
  means filling `transport_round_trip_per_person` and stay prices from that source before
  `compute_budget`.
- OSRM's public demo server is rate-limited; self-host it or add a key for production traffic.
- DuckDuckGo search is unofficial and can fail; the pipeline degrades to model knowledge.
- Sessions persist to a JSON file (single instance).
