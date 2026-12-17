from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import get_settings
from app.llm import RunTrace

_lock = threading.Lock()


def record_run(run_id: str, status: str, trace: RunTrace, total_ms: float, request: str) -> dict:
    """Append one run (per-stage latency, tokens, cost) to logs/runs.json for the dashboard."""
    s = get_settings()
    stages: dict[str, dict] = {}
    for c in trace.calls:
        st = stages.setdefault(
            c.stage,
            {
                "stage": c.stage,
                "calls": 0,
                "latency_ms": 0.0,
                "input_tokens": 0,
                "output_tokens": 0,
                "failures": 0,
            },
        )
        st["calls"] += 1
        st["latency_ms"] += c.latency_ms
        st["input_tokens"] += c.input_tokens
        st["output_tokens"] += c.output_tokens
        st["failures"] += 0 if c.ok else 1
    in_tok = sum(c.input_tokens for c in trace.calls)
    out_tok = sum(c.output_tokens for c in trace.calls)
    cost = 0.0
    for c in trace.calls:
        p_in, p_out = s.known_prices.get(c.model, (s.price_input_per_mtok, s.price_output_per_mtok))
        cost += c.input_tokens / 1e6 * p_in + c.output_tokens / 1e6 * p_out
    entry = {
        "run_id": run_id,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "status": status,
        "request": request[:80],
        "total_latency_ms": round(total_ms, 1),
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "estimated_cost_usd": round(cost, 5),
        "stages": [{**v, "latency_ms": round(v["latency_ms"], 1)} for v in stages.values()],
    }
    path = Path(s.logs_dir) / "runs.json"
    with _lock:
        try:
            runs = json.loads(path.read_text("utf-8")) if path.exists() else []
        except ValueError:
            runs = []
        runs.append(entry)
        path.write_text(json.dumps(runs[-1000:], indent=1), encoding="utf-8")
    return entry
