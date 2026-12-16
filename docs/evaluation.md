# Evaluation

- **Unit/integration tests** (`backend/tests`, run in CI): fake LLM and fake network tools.
  Cover budget arithmetic, filters, ranking, clarification, single/compare/discover modes,
  over-budget rewrite, partial failure, follow-up routing, persistence, SSE streaming.
- **Live eval** (`experiments/run_eval.py`): sends the prompts in `experiments/dataset.json` to
  the real model and checks hard properties: parsed days/budget/mode, number of options, a day
  entry per day, nothing over budget, and a clarifying question for under-specified prompts.
  Run it after changing any prompt or the model.
- **Monitoring**: `logs/runs.json` → `dashboard/app.py`.

What is *not* evaluated automatically: whether recommendations are good. Read a few outputs
after prompt changes.
