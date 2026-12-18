from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.trip import TripIntent, TripOption


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    assistant_message: str
    needs_clarification: bool = False
    intent: TripIntent | None = None
    options: list[TripOption] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    run_id: str | None = None


class Turn(BaseModel):
    role: str
    content: str


class Session(BaseModel):
    id: str
    owner: str = ""  # anonymous per-browser client id; sessions are only visible to their owner
    created_at: str
    updated_at: str
    title: str = "New trip"
    turns: list[Turn] = Field(default_factory=list)
    intent: TripIntent | None = None
    options: list[TripOption] = Field(default_factory=list)
