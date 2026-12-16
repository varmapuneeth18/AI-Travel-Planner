from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.schemas.chat import Session


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class SessionStore:
    """Small JSON-file store; fine for a single-instance deployment."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._sessions: dict[str, Session] = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                self._sessions = {k: Session.model_validate(v) for k, v in raw.items()}
            except (ValueError, OSError):
                self._sessions = {}

    def get(self, session_id: str | None) -> Session | None:
        return self._sessions.get(session_id) if session_id else None

    def create(self) -> Session:
        now = _now()
        s = Session(id=uuid.uuid4().hex[:12], created_at=now, updated_at=now)
        self._sessions[s.id] = s
        return s

    def save(self, session: Session) -> None:
        with self._lock:
            session.updated_at = _now()
            self._sessions[session.id] = session
            data = {k: v.model_dump(mode="json") for k, v in self._sessions.items()}
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(self.path)

    def list(self) -> list[Session]:
        return sorted(self._sessions.values(), key=lambda s: s.updated_at, reverse=True)

    def delete(self, session_id: str) -> bool:
        with self._lock:
            removed = self._sessions.pop(session_id, None) is not None
            if removed:
                data = {k: v.model_dump(mode="json") for k, v in self._sessions.items()}
                self.path.write_text(json.dumps(data), encoding="utf-8")
            return removed
