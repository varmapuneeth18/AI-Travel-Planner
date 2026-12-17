from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import defaultdict, deque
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
log = logging.getLogger(__name__)
GENERIC_ERROR = "The planner couldn't finish this request. Please try again."
_CLIENT_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")

app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.state.store = SessionStore(__import__("pathlib").Path(settings.logs_dir) / "sessions.json")
app.state.deps = None  # built lazily so /health works without an API key
app.state.turn_slots = asyncio.Semaphore(settings.max_concurrent_turns)
app.state.hits = defaultdict(deque)  # client ip -> recent request times


def client_id(request: Request) -> str:
    """Anonymous per-browser id (sent by the web app); scopes sessions to their creator."""
    cid = request.headers.get("x-client-id", "")
    if not _CLIENT_ID.match(cid):
        raise HTTPException(status_code=400, detail="Missing or invalid X-Client-Id header")
    return cid


def rate_limit(request: Request) -> None:
    limit = settings.rate_limit_per_minute
    if limit <= 0:
        return
    forwarded = request.headers.get("x-forwarded-for", "")
    ip = forwarded.split(",")[-1].strip() or (request.client.host if request.client else "?")
    now = time.monotonic()
    hits = request.app.state.hits[ip]
    while hits and now - hits[0] > 60:
        hits.popleft()
    if len(hits) >= limit:
        raise HTTPException(status_code=429, detail="Too many requests; wait a minute.")
    hits.append(now)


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


def check_session(request: Request, req: ChatRequest, owner: str) -> None:
    if req.session_id and request.app.state.store.get(req.session_id, owner) is None:
        raise HTTPException(status_code=404, detail="Unknown session")


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, request: Request) -> ChatResponse:
    owner = client_id(request)
    rate_limit(request)
    deps = get_deps(request)
    check_session(request, req, owner)
    try:
        async with request.app.state.turn_slots:
            return await handle_turn(deps, request.app.state.store, req, owner)
    except LLMError as exc:
        log.warning("llm error: %s", exc)
        raise HTTPException(status_code=502, detail=GENERIC_ERROR) from exc


@app.post("/api/chat/stream")
async def chat_stream(req: ChatRequest, request: Request) -> StreamingResponse:
    """Server-sent events: progress messages, then one `result` (or `error`) event."""
    owner = client_id(request)
    rate_limit(request)
    deps = get_deps(request)
    check_session(request, req, owner)
    store = request.app.state.store
    slots = request.app.state.turn_slots
    queue: asyncio.Queue[dict | None] = asyncio.Queue()

    async def progress(message: str) -> None:
        await queue.put({"type": "progress", "message": message})

    async def worker() -> None:
        try:
            async with slots:
                result = await handle_turn(deps, store, req, owner, progress)
            await queue.put({"type": "result", "data": json.loads(result.model_dump_json())})
        except asyncio.CancelledError:
            raise
        except Exception:  # surfaced to the client instead of a dropped stream
            log.exception("turn failed")
            await queue.put({"type": "error", "message": GENERIC_ERROR})
        finally:
            await queue.put(None)

    async def events() -> AsyncIterator[str]:
        task = asyncio.create_task(worker())
        await queue.put({"type": "progress", "message": "Starting…"})
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15)
                except TimeoutError:
                    yield ": keepalive\n\n"  # keeps proxies from closing a quiet stream
                    continue
                if item is None:
                    break
                yield f"data: {json.dumps(item)}\n\n"
        finally:
            task.cancel()

    return StreamingResponse(
        events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


@app.get("/api/sessions")
def list_sessions(request: Request) -> list[dict]:
    owner = client_id(request)
    return [
        {"id": s.id, "title": s.title, "updated_at": s.updated_at, "options": len(s.options)}
        for s in request.app.state.store.list(owner)
    ]


@app.get("/api/sessions/{session_id}", response_model=Session, response_model_exclude={"owner"})
def get_session(session_id: str, request: Request) -> Session:
    session = request.app.state.store.get(session_id, client_id(request))
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown session")
    return session


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str, request: Request) -> dict:
    if not request.app.state.store.delete(session_id, client_id(request)):
        raise HTTPException(status_code=404, detail="Unknown session")
    return {"deleted": session_id}
