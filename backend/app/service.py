from __future__ import annotations

import time
import uuid

from app.llm import start_trace
from app.observability import record_run
from app.pipeline import refine
from app.pipeline.deps import Deps
from app.pipeline.graph import PState, run_graph
from app.schemas.chat import ChatRequest, ChatResponse, Session, Turn
from app.store import SessionStore


def _history(session: Session, limit: int = 6) -> str:
    return "\n".join(f"{t.role}: {t.content}" for t in session.turns[-limit:])


async def handle_turn(
    deps: Deps, store: SessionStore, req: ChatRequest, on_progress=None
) -> ChatResponse:
    run_id = uuid.uuid4().hex[:10]
    trace = start_trace()
    started = time.perf_counter()
    session = store.get(req.session_id) or store.create()
    if not session.turns:
        session.title = req.message.strip()[:60]
    history = _history(session)
    session.turns.append(Turn(role="user", content=req.message))
    status = "completed"
    try:
        warnings: list[str] = []
        if session.options and session.intent:
            decision = await refine.decide(deps, session.intent, session.options, req.message)
            if decision.start_over:
                state = await run_graph(deps, PState(message=req.message), on_progress)
            elif refine.search_changed(session.intent, decision.intent):
                if on_progress:
                    await on_progress("Searching again with your changes…")
                state = await run_graph(
                    deps, PState(intent=decision.intent, message=""), on_progress
                )
            else:
                if on_progress:
                    await on_progress("Updating your plans…")
                options, message = await refine.rebuild(
                    deps,
                    decision.intent,
                    session.options,
                    decision.instruction,
                    decision.target_option_id,
                )
                state = PState(intent=decision.intent, options=options, assistant_message=message)
        else:
            state = await run_graph(deps, PState(message=req.message, history=history), on_progress)

        needs_clarification = bool(state.get("needs_clarification"))
        if not needs_clarification:
            session.intent = state.get("intent", session.intent)
            session.options = state.get("options", [])
        reply = state.get("assistant_message", "")
        warnings = list(state.get("notes", []))
        session.turns.append(Turn(role="assistant", content=reply))
        store.save(session)
        return ChatResponse(
            session_id=session.id,
            assistant_message=reply,
            needs_clarification=needs_clarification,
            intent=session.intent if not needs_clarification else state.get("intent"),
            options=session.options,
            warnings=warnings,
            run_id=run_id,
        )
    except Exception:
        status = "failed"
        raise
    finally:
        record_run(run_id, status, trace, (time.perf_counter() - started) * 1000, req.message)
