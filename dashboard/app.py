from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

LOGS_DIR = Path(__file__).resolve().parents[1] / "logs"

st.set_page_config(page_title="Travel Planner Monitoring", layout="wide")
st.title("AI Travel Planner Monitoring")

path = LOGS_DIR / "runs.json"
runs = json.loads(path.read_text("utf-8")) if path.exists() else []
if not runs:
    st.info("No runs yet. Send a request through the app and refresh.")
    st.stop()

df = pd.DataFrame(runs)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Runs", len(df))
c2.metric("Failure rate", f"{(df['status'] != 'completed').mean():.1%}")
c3.metric("Median latency (s)", round(df["total_latency_ms"].median() / 1000, 1))
c4.metric("Avg est. cost / run (USD)", round(df["estimated_cost_usd"].mean(), 4))

st.subheader("Latency per run (s)")
st.line_chart(df.set_index("at")["total_latency_ms"] / 1000)

st.subheader("Per-stage latency and tokens")
stages = pd.DataFrame([{"run_id": r["run_id"], **s} for r in runs for s in r.get("stages", [])])
if not stages.empty:
    agg = stages.groupby("stage").agg(
        calls=("calls", "sum"),
        avg_latency_ms=("latency_ms", "mean"),
        input_tokens=("input_tokens", "sum"),
        output_tokens=("output_tokens", "sum"),
        validation_failures=("failures", "sum"),
    )
    st.bar_chart(agg["avg_latency_ms"])
    st.dataframe(agg)

st.subheader("Recent runs")
st.dataframe(
    df.sort_values("at", ascending=False).drop(columns=["stages"]), use_container_width=True
)
