from __future__ import annotations

import asyncio
import json
import logging
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.schemas.chat import Session

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class SessionStore:
    """Small JSON-file store; fine for a single-instance deployment (see docs/deployment.md).

    Sessions belong to an anonymous client id and are never visible to other clients. `get`
    returns a copy, so a failed turn can't leave half-applied state behind: only `save` commits.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._session_locks: dict[str, asyncio.Lock] = {}
        self._sessions: dict[str, Session] = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                log.warning("could not read %s; starting empty", path)
                raw = {}
            for key, value in raw.items():
                try:
                    self._sessions[key] = Session.model_validate(value)
                except ValueError:
                    log.warning("dropping unreadable session %s", key)

    def get(self, session_id: str | None, owner: str) -> Session | None:
        s = self._sessions.get(session_id) if session_id else None
        return s.model_copy(deep=True) if s and s.owner == owner else None

    def create(self, owner: str) -> Session:
        """A new session that is NOT stored until `save` is called."""
        now = _now()
        return Session(id=uuid.uuid4().hex[:16], owner=owner, created_at=now, updated_at=now)

    def lock(self, session_id: str) -> asyncio.Lock:
        """Serialise turns on one session so two requests can't overwrite each other."""
        return self._session_locks.setdefault(session_id, asyncio.Lock())

    def _flush(self) -> None:
        data = {k: v.model_dump(mode="json") for k, v in self._sessions.items()}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self.path)

    def save(self, session: Session) -> None:
        with self._lock:
            session.updated_at = _now()
            self._sessions[session.id] = session.model_copy(deep=True)
            self._flush()

    def list(self, owner: str) -> list[Session]:
        mine = [s for s in self._sessions.values() if s.owner == owner]
        return sorted(mine, key=lambda s: s.updated_at, reverse=True)

    def delete(self, session_id: str, owner: str) -> bool:
        with self._lock:
            s = self._sessions.get(session_id)
            if s is None or s.owner != owner:
                return False
            del self._sessions[session_id]
            self._session_locks.pop(session_id, None)
            self._flush()
            return True
