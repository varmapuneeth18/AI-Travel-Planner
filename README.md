# AI Travel Planner

Describe a trip in plain English and get **ranked options with day-by-day plans and a cost
breakdown**. No forms.

> "I have 3 days and about $800 for two. We love beaches and good food and can drive up to
> 4 hours from San Jose."

The planner works out what you want, finds places that fit your time, budget and range (or goes
deep on one place you name), and returns several options you can compare, then refine by chatting:
"cheaper", "more food", "make it 5 days".

## What it does

| You say | You get |
|---|---|
| Days, budget, interests, how far you'll go, transport limits, pace, constraints (any subset) | A parsed brief. If something essential is missing (days, or a starting point for an open-ended ask) it asks one question instead of guessing |
| "Where should I go?" | 3–4 destinations within your range and budget, ranked, each with its own itinerary |
| One place ("2 days in Santa Cruz") | 3 itinerary styles for that place: Best overall, Budget saver, Experience-rich |
| "Paris or Rome?" | Both, side by side |
| A follow-up ("cheaper", "swap day 2", "start from Monterey instead") | Only what's affected is regenerated. Changing a budget or interests rewrites the plans; changing the origin or distance searches again |

### How it's grounded

- **Distances and drive times** — OpenStreetMap routing (OSRM) for road trips; clearly-labelled
  estimates for flights/trains.
- **Weather** — Open-Meteo forecast when the dates are within 16 days, otherwise the same dates
  last year ("typical" climate).
- **Places** — web search snippets (DuckDuckGo) are given to the model as context; source links
  are shown.
- **Models** — scouting and plan writing use `MODEL` (Sonnet 5.5); the light extraction stages
  (`FAST_STAGES`: reading your request and your follow-ups) use `FAST_MODEL` (Haiku 5.5). Haiku
  was tried for plan writing and produced malformed or over-budget plans too often.
  `known_prices` in `core/config.py` drives the per-model cost estimate.
- **Money** — the model proposes per-item prices; **the totals are summed by code, not by the
  model**. If a plan is over budget it is rewritten up to 3 times with the overage as feedback; if it
  still doesn't fit, it's shown with an explicit "over budget by X" warning.
- **Prices are estimates** and labelled that way. Live flight/hotel pricing (e.g. Amadeus) is the
  planned next step; the budget code already isolates those line items.

## Architecture

```
chat message ─▶ parse intent ─▶ [missing days/origin? ─▶ ask a question]
                    │
                    ▼
        propose candidates (LLM) ─▶ geocode · route · weather · search (free APIs)
                    │                         │
                    ▼                         ▼
              filter by range/budget/modes ─▶ build one plan per option (parallel)
                                                 │  budget summed in code, retry if over
                                                 ▼
                                      rank (interest · budget · distance · weather)
```

Orchestrated with LangGraph (`backend/app/pipeline/graph.py`); every LLM call returns a
schema-validated object (tool use with the pydantic JSON schema, one automatic repair retry).
See [docs/architecture.md](docs/architecture.md).

## Quick start

Requirements: Python 3.11+, Node 20+, an [Anthropic API key](https://console.anthropic.com/).

```bash
# 1. Backend (terminal 1)
scripts/dev-backend.sh          # first run creates backend/.env — add ANTHROPIC_API_KEY, re-run

# 2. Frontend (terminal 2)
cp frontend/.env.example frontend/.env.local
scripts/dev-frontend.sh         # http://localhost:3000
```

If port 3000 is taken, Next.js picks another one; add that origin to `CORS_ORIGINS` in
`backend/.env`.

Optional monitoring dashboard (latency, tokens, estimated cost per run):

```bash
pip install -r dashboard/requirements.txt && streamlit run dashboard/app.py
```

## API

| Endpoint | Purpose |
|---|---|
| `POST /api/chat` | `{message, session_id?}` → options, intent, assistant message |
| `POST /api/chat/stream` | Same, as server-sent events (`progress` … then `result`) |
| `GET /api/sessions`, `GET/DELETE /api/sessions/{id}` | Saved trips |
| `GET /health` | Liveness + whether an API key is configured |

Chat and session endpoints require an `X-Client-Id` header (any 8–64 char `[A-Za-z0-9-]` id; the
web app generates one per browser). Sessions are visible only to the client id that created them.

Interactive docs at `http://localhost:8000/docs`.

## Development

```bash
cd backend && .venv/bin/pytest -q          # 28 offline tests (fake LLM + fake network tools)
cd backend && .venv/bin/ruff check . && .venv/bin/black --check . && .venv/bin/mypy app
cd frontend && npm run lint && npm run typecheck && npm run build
backend/.venv/bin/python experiments/run_eval.py   # live eval against the real model (costs cents)
```

CI runs all of the above except the live eval.

## Deploying

Cloud Run via `deployment/cloudbuild.yaml` or Terraform. Details and caveats (sessions are
stored in a local JSON file, so use a single instance or add a database): [docs/deployment.md](docs/deployment.md).

## Project layout

```
backend/app/
  api/         FastAPI app (chat, SSE stream, sessions)
  pipeline/    intent → candidates → builder → ranking → refine, plus the LangGraph wiring
  tools/       geocoding + OSRM routing, Open-Meteo weather, web search
  schemas/     pydantic models shared by the LLM output contract and the API
  llm.py       Claude wrapper (structured output, metrics)
frontend/      Next.js chat UI (option cards, detail view, saved trips, print to PDF)
dashboard/     Streamlit monitoring
experiments/   live evaluation prompts and checks
```
