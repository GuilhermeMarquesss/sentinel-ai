import os
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents.models import MockModel, ModelError, Ollama
from app.api.main import app
from app.db.store import connect, migrate
from app.workers.main import process_one

client = TestClient(app)


@pytest.fixture
def run(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    migrate()
    assert client.get(f"/v1/runs/{uuid4()}").status_code == 404
    response = client.post("/v1/runs", json={"prompt": "Review synthetic order 42"})
    assert response.status_code == 202
    path = "/v1/runs/" + response.json()["run_id"]
    assert client.get(path).json()["status"] == "queued"
    return path


@pytest.mark.parametrize("prompt", [" ", 1, None, "x" * 4001, "x\x00"])
def test_invalid(prompt):
    response = client.post("/v1/runs", json={"prompt": prompt})
    assert response.status_code == 422
    assert response.json() == {"detail": {"code": "invalid_request"}}


def test_restart_and_exclusion(run):
    def interrupt(prompt):
        assert client.get(run).json()["status"] == "running"
        assert not process_one(MockModel())
        raise SystemExit

    with pytest.raises(SystemExit):
        process_one(Mock(generate=interrupt))
    model = Mock(wraps=MockModel())
    assert process_one(model)
    model.generate.assert_called_once_with("Review synthetic order 42")
    result = client.get(run).json()
    assert result["status"] == "completed"
    assert result["evidence"] == []
    assert result["output"] == MockModel().generate("same")
    assert not process_one(MockModel())


def test_checkpoint_before_terminal_update(run, monkeypatch):
    with connect() as db:
        original = type(db).execute

    def interrupt(db, query, *args, **kwargs):
        if str(query).startswith("UPDATE runs SET status=%s"):
            raise SystemExit
        return original(db, query, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(type(db), "execute", interrupt)
        with pytest.raises(SystemExit):
            process_one(MockModel())
    model = Mock()
    assert process_one(model)
    model.generate.assert_not_called()
    assert client.get(run).json()["status"] == "completed"


def test_failure(run):
    model = Mock()
    model.generate.side_effect = ModelError("private")
    assert process_one(model)
    result = client.get(run).json()
    assert result["status"] == "failed"
    assert result["error"] == "model_unavailable"
    assert "private" not in str(result)
    assert not process_one(model)


@pytest.mark.parametrize("done", [True, False])
def test_ollama(monkeypatch, done):
    def respond(url, json):
        assert json["stream"] is False
        return httpx.Response(
            200,
            json={"done": done, "response": "summary"},
            request=httpx.Request("POST", url),
        )

    fake = Mock(post=respond)
    from contextlib import nullcontext

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: nullcontext(fake))
    model = Ollama("test", "http://localhost:11434")
    if done:
        assert model.generate("test") == "summary"
    else:
        with pytest.raises(ModelError):
            model.generate("test")
