from __future__ import annotations

import json

import pytest
from app.api.main import app
from app.pipeline.deps import Deps
from app.schemas.trip import TripIntent
from app.store import SessionStore
from fastapi.testclient import TestClient

from tests.conftest import FakeLLM, make_draft, proposals


@pytest.fixture
def client(toolbox, tmp_path):
    intent = TripIntent(origin="San Jose, CA", days=2, travelers=1, budget_total=1500)
    llm = FakeLLM(
        TripIntent=lambda u: intent,
        CandidateList=lambda u: proposals("Santa Cruz", "Monterey"),
        OptionDraft=lambda u: make_draft(2),
    )
    app.state.deps = Deps(llm=llm, tools=toolbox)
    app.state.store = SessionStore(tmp_path / "sessions.json")
    app.state.hits.clear()
    yield TestClient(app, headers={"X-Client-Id": "client-aaaa-1111"})
    app.state.deps = None


def test_health_without_key(client):
    assert client.get("/health").json()["status"] == "ok"


def test_chat_roundtrip_and_session_listing(client):
    r = client.post("/api/chat", json={"message": "2 days near San Jose"})
    assert r.status_code == 200
    body = r.json()
    assert len(body["options"]) == 2 and body["options"][0]["rank"] == 1
    sid = body["session_id"]
    assert client.get(f"/api/sessions/{sid}").json()["options"]
    assert client.get("/api/sessions").json()[0]["id"] == sid
    assert client.delete(f"/api/sessions/{sid}").status_code == 200
    assert client.get(f"/api/sessions/{sid}").status_code == 404


def test_unknown_session_is_404(client):
    assert client.post("/api/chat", json={"message": "hi", "session_id": "nope"}).status_code == 404


def test_empty_message_rejected(client):
    assert client.post("/api/chat", json={"message": ""}).status_code == 422


def test_stream_emits_progress_then_result(client):
    with client.stream("POST", "/api/chat/stream", json={"message": "2 days near San Jose"}) as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    types = [e["type"] for e in events]
    assert types[0] == "progress" and types[-1] == "result"
    assert any("plans" in e.get("message", "").lower() for e in events if e["type"] == "progress")
    assert len(events[-1]["data"]["options"]) == 2


def test_missing_api_key_returns_503(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.chdir("/tmp")  # avoid picking up a real backend/.env
    get_settings.cache_clear()
    app.state.deps = None
    c = TestClient(app, headers={"X-Client-Id": "client-aaaa-1111"})
    assert c.post("/api/chat", json={"message": "hi"}).status_code == 503


def test_sessions_are_private_to_their_client(client):
    sid = client.post("/api/chat", json={"message": "2 days near San Jose"}).json()["session_id"]
    other = {"X-Client-Id": "client-bbbb-2222"}
    assert client.get("/api/sessions", headers=other).json() == []
    assert client.get(f"/api/sessions/{sid}", headers=other).status_code == 404
    assert client.delete(f"/api/sessions/{sid}", headers=other).status_code == 404
    assert (
        client.post(
            "/api/chat", json={"message": "x", "session_id": sid}, headers=other
        ).status_code
        == 404
    )
    assert "owner" not in client.get(f"/api/sessions/{sid}").json()


def test_missing_client_id_rejected(client):
    r = client.post("/api/chat", json={"message": "hi"}, headers={"X-Client-Id": ""})
    assert r.status_code == 400


def test_stream_unknown_session_is_404(client):
    r = client.post("/api/chat/stream", json={"message": "hi", "session_id": "nope"})
    assert r.status_code == 404


def test_rate_limit(client, monkeypatch):
    from app.api.main import settings

    monkeypatch.setattr(settings, "rate_limit_per_minute", 2)
    codes = [
        client.post("/api/chat", json={"message": "hi", "session_id": "x"}).status_code
        for _ in range(3)
    ]
    assert codes == [404, 404, 429]


def test_errors_do_not_leak_details(client):
    client.app.state.deps = Deps(
        llm=FakeLLM(), tools=client.app.state.deps.tools
    )  # no script -> KeyError
    with client.stream("POST", "/api/chat/stream", json={"message": "x"}) as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    err = events[-1]
    assert (
        err["type"] == "error"
        and "KeyError" not in err["message"]
        and "Intent" not in err["message"]
    )
