from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.pipeline import candidates as cand_mod
from app.pipeline.builder import build_options
from app.pipeline.deps import Deps
from app.pipeline.intent import parse_intent
from app.pipeline.messages import compose_message
from app.pipeline.ranking import rank_options
from app.schemas.trip import Candidate, TripIntent, TripOption


class PState(TypedDict, total=False):
    message: str
    history: str
    intent: TripIntent
    candidates: list[Candidate]
    options: list[TripOption]
    notes: list[str]
    assistant_message: str
    needs_clarification: bool


PROGRESS = {
    "parse": "Understanding your request…",
    "find_candidates": "Finding places, distances and weather…",
    "build": "Writing day-by-day plans…",
    "rank": "Ranking options…",
}


def build_graph(deps: Deps):
    async def parse(state: PState) -> PState:
        intent = await parse_intent(deps, state["message"], state.get("history", ""))
        question = intent.missing_essentials()
        if question:
            return {"intent": intent, "needs_clarification": True, "assistant_message": question}
        return {"intent": intent, "needs_clarification": False}

    async def find_candidates(state: PState) -> PState:
        intent = state["intent"]
        proposals = await cand_mod.propose(deps, intent)
        enriched = await cand_mod.enrich(deps, intent, proposals)
        chosen, notes = cand_mod.preselect(deps, intent, enriched)
        return {"candidates": chosen, "notes": notes}

    async def build(state: PState) -> PState:
        options = await build_options(deps, state["intent"], state["candidates"])
        return {"options": options}

    async def rank(state: PState) -> PState:
        intent = state["intent"]
        options = rank_options(intent, state.get("options", []))
        return {
            "options": options,
            "assistant_message": compose_message(intent, options, state.get("notes", [])),
        }

    def entry(state: PState) -> str:
        return "find_candidates" if state.get("intent") and not state.get("message") else "parse"

    def after_parse(state: PState) -> str:
        return "end" if state.get("needs_clarification") else "find_candidates"

    def after_candidates(state: PState) -> str:
        return "build" if state.get("candidates") else "rank"

    g = StateGraph(PState)
    g.add_node("parse", parse)
    g.add_node("find_candidates", find_candidates)
    g.add_node("build", build)
    g.add_node("rank", rank)
    g.add_conditional_edges(START, entry, {"parse": "parse", "find_candidates": "find_candidates"})
    g.add_conditional_edges(
        "parse", after_parse, {"end": END, "find_candidates": "find_candidates"}
    )
    g.add_conditional_edges("find_candidates", after_candidates, {"build": "build", "rank": "rank"})
    g.add_edge("build", "rank")
    g.add_edge("rank", END)
    return g.compile()


async def run_graph(deps: Deps, initial: PState, on_progress=None) -> PState:
    """Run the graph, reporting node completions, and return the merged final state."""
    if deps.graph is None:
        deps.graph = build_graph(deps)
    graph = deps.graph
    final: dict[str, Any] = dict(initial)
    async for update in graph.astream(initial, stream_mode="updates"):
        for node, delta in update.items():
            final.update(delta or {})
            if on_progress and node in PROGRESS:
                nxt = {"parse": "find_candidates", "find_candidates": "build", "build": "rank"}.get(
                    node
                )
                if nxt and not final.get("needs_clarification"):
                    await on_progress(PROGRESS[nxt])
    return final  # type: ignore[return-value]
