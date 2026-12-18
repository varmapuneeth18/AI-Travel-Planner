"""Live evaluation: runs real prompts through the pipeline and checks hard constraints.

Needs ANTHROPIC_API_KEY in backend/.env (costs a few cents per prompt).
Usage: backend/.venv/bin/python experiments/run_eval.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / "backend" / ".env")

from app.llm import AnthropicLLM  # noqa: E402
from app.pipeline.deps import Deps  # noqa: E402
from app.pipeline.graph import PState, run_graph  # noqa: E402


def check(case: dict, state: dict) -> list[str]:
    problems: list[str] = []
    if case.get("expect_clarification"):
        if not state.get("needs_clarification"):
            problems.append("expected a clarifying question")
        return problems
    intent, options = state["intent"], state.get("options", [])
    if state.get("needs_clarification"):
        return ["unexpected clarifying question: " + state["assistant_message"]]
    if intent.days != case["days"]:
        problems.append(f"days {intent.days} != {case['days']}")
    if "budget_total" in case and intent.budget_total != case["budget_total"]:
        problems.append(f"budget {intent.budget_total} != {case['budget_total']}")
    if intent.mode != case["expect_mode"]:
        problems.append(f"mode {intent.mode} != {case['expect_mode']}")
    if len(options) < case["min_options"]:
        problems.append(f"only {len(options)} options (< {case['min_options']})")
    for o in options:
        if len(o.draft.days) != case["days"]:
            problems.append(f"{o.id}: {len(o.draft.days)} day entries")
        if o.budget.within_budget is False:
            problems.append(f"{o.id}: over budget by {o.budget.over_by}")
    return problems


async def main() -> int:
    deps = Deps(llm=AnthropicLLM())
    cases = json.loads((Path(__file__).parent / "dataset.json").read_text())
    if len(sys.argv) > 1:  # e.g. `run_eval.py 0 2` runs only cases 0 and 2
        cases = [cases[int(i)] for i in sys.argv[1:]]
    failures = 0
    for case in cases:
        state = await run_graph(deps, PState(message=case["prompt"]))
        problems = check(case, state)
        failures += bool(problems)
        print(("PASS " if not problems else "FAIL ") + case["prompt"][:70])
        for p in problems:
            print("   -", p)
    print(f"\n{len(cases) - failures}/{len(cases)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
