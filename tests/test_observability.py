import json
import logging
import os
from contextlib import nullcontext
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents.models import MockModel, Ollama
from app.api.main import app
from app.db.store import connect, create_run, migrate
from app.workers.main import process_one

client = TestClient(app)


@pytest.fixture(autouse=True)
def database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    migrate()


def events(key, cursor=0):
    response = client.get(
        f"/v1/runs/{key}/events", headers={"Last-Event-ID": str(cursor)}
    )
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text.endswith("event: end\ndata: {}\n\n")
    frames = response.text.strip().split("\n\n")[:-1]
    return [
        (int(frame.splitlines()[0][4:]), json.loads(frame.splitlines()[2][6:]))
        for frame in frames
    ]


def test_replay_and_privacy(caplog):
    caplog.set_level(logging.INFO, logger="app.observability.tracing")
    key = create_run("private prompt 723")
    model = Mock()
    model.generate.return_value = "private response 502"
    assert process_one(model)
    rows = events(key)
    assert [entry.get("status", entry.get("operation")) for _, entry in rows] == [
        "queued",
        "running",
        "generation",
        "completed",
    ]
    assert events(key, rows[1][0]) == rows[2:]
    assert events(key, rows[-1][0]) == []
    span = rows[2][1]
    assert span["duration_ms"] >= 0 and len(span["trace_id"]) == 32
    assert "input_tokens" not in span and "output_tokens" not in span
    assert "operation=generation" in caplog.text
    assert "private" not in caplog.text + str(rows) + client.get("/v1/runs").text


def test_usage(monkeypatch):
    key = create_run("synthetic")
    result = httpx.Response(
        200,
        json={
            "done": True,
            "response": "Example",
            "prompt_eval_count": 27,
            "eval_count": 6,
        },
        request=httpx.Request("POST", "http://localhost"),
    )
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: nullcontext(Mock(post=Mock(return_value=result))),
    )
    assert process_one(Ollama("test", "http://localhost"))
    span = events(key)[2][1]
    assert (span["input_tokens"], span["output_tokens"]) == (27, 6)


def test_denied_tool_and_redaction(monkeypatch, caplog):
    from app.agents import workflow

    monkeypatch.setattr(
        workflow, "search", lambda *_: [{"score": 0.83, "quote": "private excerpt"}]
    )
    key = create_run(
        "test",
        retrieval={},
        tool_request={
            "name": "propose_purchase",
            "arguments": {
                "supplier_id": "SUP-001",
                "amount_cents": 123,
                "currency": "USD",
            },
        },
    )
    assert process_one(MockModel())
    rows = events(key)
    assert rows[2][1]["scores"] == [0.83]
    assert rows[-2][1]["tool"] == "propose_purchase"
    assert rows[-2][1]["outcome"] == "error"
    assert rows[-1][1]["status"] == "failed"
    assert "private excerpt" not in caplog.text + str(rows)
    assert "SUP-001" not in str(rows)


def test_history_and_ui():
    key = create_run("test")
    assert process_one(MockModel())
    with connect() as db:
        db.execute(
            "INSERT INTO evaluation_results VALUES (%s,'demo_metric',0.5)", (key,)
        )
    assert client.get(f"/v1/runs/{key}").json()["evaluations"] == [
        {"metric": "demo_metric", "score": 0.5}
    ]
    assert client.get(f"/v1/runs/{uuid4()}/events").status_code == 404
    assert (
        client.get(
            f"/v1/runs/{key}/events", headers={"Last-Event-ID": "-1"}
        ).status_code
        == 422
    )
    response = client.get("/")
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert "Run monitor" in response.text
    assert "innerHTML" not in client.get("/assets/app.js").text


def test_telemetry_does_not_record_exceptions_or_secrets(caplog):
    from app.observability.tracing import operation

    caplog.set_level(logging.INFO, logger="app.observability.tracing")
    key = create_run("test")
    with connect() as db:
        db.execute("UPDATE runs SET status='running' WHERE run_id=%s", (key,))
    with pytest.raises(ValueError), operation(key, "generation") as span:
        span.set_attribute("authorization", "Bearer synthetic-credential")
        span.set_attribute("prompt", "sensitive-text")
        raise ValueError("sensitive-exception")
    assert process_one(MockModel())
    rows = events(key)
    assert rows[2][1]["outcome"] == "error"
    for secret in ["synthetic-credential", "sensitive-text", "sensitive-exception"]:
        assert secret not in caplog.text + str(rows)


def test_replay_multiple_pages():
    key = create_run("test")
    with connect() as db:
        db.execute(
            """INSERT INTO run_events(run_id,kind,details)
            SELECT %s,'span',jsonb_build_object('operation','generation')
            FROM generate_series(1,104)""",
            (key,),
        )
    assert process_one(MockModel())
    rows = events(key)
    assert len(rows) == 108
    assert [i for i, _ in rows] == sorted({i for i, _ in rows})
    assert events(key, rows[98][0]) == rows[99:]
