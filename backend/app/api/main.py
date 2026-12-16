from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from app.core.config import get_settings
from app.llm import AnthropicLLM, LLMError
from app.pipeline.deps import Deps
from app.schemas.chat import ChatRequest, ChatResponse, Session
from app.service import handle_turn
from app.store import SessionStore
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

load_dotenv()
settings = get_settings()

app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.state.store = SessionStore(__import__("pathlib").Path(settings.logs_dir) / "sessions.json")
app.state.deps = None  # built lazily so /health works without an API key


def get_deps(request: Request) -> Deps:
    if request.app.state.deps is None:
        try:
            request.app.state.deps = Deps(llm=AnthropicLLM())
        except LLMError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    return request.app.state.deps


@app.get("/health")
def health(request: Request) -> dict:
    return {
        "status": "ok",
        "llm_configured": bool(settings.anthropic_api_key) or request.app.state.deps is not None,
    }


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, request: Request) -> ChatResponse:
    deps = get_deps(request)
    if req.session_id and request.app.state.store.get(req.session_id) is None:
        raise HTTPException(status_code=404, detail="Unknown session")
    try:
        return await handle_turn(deps, request.app.state.store, req)
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/chat/stream")
async def chat_stream(req: ChatRequest, request: Request) -> StreamingResponse:
    """Server-sent events: progress messages, then one `result` (or `error`) event."""
    deps = get_deps(request)
    store = request.app.state.store
    queue: asyncio.Queue[dict | None] = asyncio.Queue()

    async def progress(message: str) -> None:
        await queue.put({"type": "progress", "message": message})

    async def worker() -> None:
        try:
            result = await handle_turn(deps, store, req, progress)
            await queue.put({"type": "result", "data": json.loads(result.model_dump_json())})
        except Exception as exc:  # surfaced to the client instead of a dropped stream
            await queue.put({"type": "error", "message": str(exc)[:300]})
        finally:
            await queue.put(None)

    async def events() -> AsyncIterator[str]:
        task = asyncio.create_task(worker())
        await queue.put({"type": "progress", "message": "Starting…"})
        try:
            while (item := await queue.get()) is not None:
                yield f"data: {json.dumps(item)}\n\n"
        finally:
            task.cancel()

    return StreamingResponse(
        events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


@app.get("/api/sessions")
def list_sessions(request: Request) -> list[dict]:
    return [
        {"id": s.id, "title": s.title, "updated_at": s.updated_at, "options": len(s.options)}
        for s in request.app.state.store.list()
    ]


@app.get("/api/sessions/{session_id}", response_model=Session)
def get_session(session_id: str, request: Request) -> Session:
    session = request.app.state.store.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown session")
    return session


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str, request: Request) -> dict:
    if not request.app.state.store.delete(session_id):
        raise HTTPException(status_code=404, detail="Unknown session")
    return {"deleted": session_id}
