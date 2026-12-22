import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.agents.models import MockModel
from app.api.main import app
from app.db.store import connect, migrate
from app.policies import approvals
from app.workers.main import process_one

api = TestClient(app)
buyer = {"Authorization": "Bearer " + "b" * 32}
reviewer = {"Authorization": "Bearer " + "r" * 32}
payload = {"supplier_id": "SUP-001", "currency": "USD", "amount_cents": 5000}


@pytest.fixture(autouse=True)
def database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("BUYER_TOKEN", "b" * 32)
    monkeypatch.setenv("APPROVER_TOKEN", "r" * 32)
    monkeypatch.setenv("APPROVER_ID", "reviewer-demo")
    migrate()


def submit():
    body = {
        "prompt": "Synthetic proposal",
        "tool_request": {"name": "propose_purchase", "arguments": payload},
    }
    response = api.post("/v1/runs", json=body, headers=buyer)
    assert response.status_code == 202
    return "/v1/runs/" + response.json()["run_id"]


def read(path):
    return api.get(path).json()


def waiting():
    path = submit()
    assert process_one(MockModel())
    result = read(path)
    assert result["status"] == "awaiting_approval"
    assert result["simulated_purchase"] is None
    return path


def decide(path, decision="approve", key=None, headers=reviewer, digest=None):
    body = {
        "decision": decision,
        "payload_hash": digest or read(path)["approval"]["payload_hash"],
    }
    return api.post(
        path + "/approval",
        json=body,
        headers=headers | {"Idempotency-Key": key or uuid4().hex},
    )


def expire(path):
    with connect() as db:
        db.execute(
            "UPDATE approvals SET expires_at=clock_timestamp() WHERE run_id=%s",
            (path.split("/")[-1],),
        )


def test_restart_and_concurrent_replay():
    path = waiting()
    assert not process_one(Mock())
    key = uuid4().hex
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: decide(path, key=key), range(2)))
    assert all(r.status_code == 200 for r in results)
    assert read(path)["status"] == "queued"
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(lambda _: process_one(Mock()), range(2))) == 1
    assert decide(path, key=key).status_code == 200
    assert decide(path, "reject", key).status_code == 409
    result = read(path)
    assert result["status"] == "completed"
    assert result["simulated_purchase"] == payload
    assert result["approval"]["actor"] == "reviewer-demo"
    assert [e["event"] for e in result["approval_events"]] == [
        "requested",
        "approve",
        "simulated_purchase",
    ]
    assert api.post(path + "/cancel", headers=buyer).status_code == 409
    assert not process_one(Mock())


def test_rejection_and_cross_run_replay():
    first = waiting()
    second = waiting()
    key = uuid4().hex
    assert decide(first, "reject", key).status_code == 200
    assert decide(first).status_code == 409
    assert decide(second, key=key).status_code == 409
    assert (
        decide(second, digest=read(first)["approval"]["payload_hash"]).status_code
        == 409
    )
    assert decide(second, "reject").status_code == 200
    assert not process_one(Mock())
    for path in [first, second]:
        assert read(path)["status"] == "rejected"
        assert read(path)["simulated_purchase"] is None


def test_identity_and_key(monkeypatch):
    path = waiting()
    for headers in [{}, buyer]:
        assert decide(path, headers=headers).status_code == 401
    assert (
        api.post(
            path + "/approval",
            json={"decision": "approve", "payload_hash": "a" * 64},
            headers=reviewer,
        ).status_code
        == 422
    )
    assert decide(path, digest="0" * 64).status_code == 409
    monkeypatch.setenv("APPROVER_TOKEN", "b" * 32)
    assert decide(path, headers=buyer).status_code == 403
    assert read(path)["status"] == "awaiting_approval"
    assert api.post(path + "/cancel", headers=reviewer).status_code == 401
    assert api.post(path + "/cancel", headers=buyer).status_code == 200


@pytest.mark.parametrize("stage", ["sweep", "submission", "execution"])
def test_expiry(stage):
    path = waiting()
    if stage == "execution":
        assert decide(path).status_code == 200
    expire(path)
    if stage == "submission":
        assert decide(path).status_code == 409
    else:
        assert process_one(Mock())
    result = read(path)
    assert result["status"] == "failed"
    assert result["error"] == "approval_expired"
    assert result["simulated_purchase"] is None


@pytest.mark.parametrize("approved", [False, True])
def test_payload_change(approved):
    path = waiting()
    if approved:
        assert decide(path).status_code == 200
    with connect() as db:
        db.execute(
            """UPDATE tool_audit SET result=jsonb_set(result,'{amount_cents}','100')
                       WHERE run_id=%s""",
            (path.split("/")[-1],),
        )
    if approved:
        assert process_one(Mock())
    else:
        assert decide(path).status_code == 409
    assert read(path)["error"] == "payload_changed"
    assert read(path)["simulated_purchase"] is None


@pytest.mark.parametrize("stage", ["queued", "waiting", "approved"])
def test_cancellation(stage):
    path = submit() if stage == "queued" else waiting()
    if stage == "approved":
        assert decide(path).status_code == 200
    for _ in range(2):
        assert api.post(path + "/cancel", headers=buyer).status_code == 200
    if stage != "queued":
        assert decide(path).status_code == 409
    assert not process_one(Mock())
    result = read(path)
    assert result["status"] == "cancelled"
    assert result["simulated_purchase"] is None
    assert result["approval_events"][-1]["event"] == "cancelled"


def test_interrupt_recovery(monkeypatch):
    path = submit()
    with monkeypatch.context() as patch:
        patch.setattr(approvals, "suspend", Mock(side_effect=SystemExit))
        with pytest.raises(SystemExit):
            process_one(MockModel())
    assert process_one(Mock())
    assert read(path)["status"] == "awaiting_approval"
    assert decide(path).status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(approvals, "execute", Mock(side_effect=SystemExit))
        with pytest.raises(SystemExit):
            process_one(Mock())
    assert process_one(Mock())
    assert read(path)["simulated_purchase"] == payload


def test_action_rollback(monkeypatch):
    path = waiting()
    assert decide(path).status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(approvals, "event", Mock(side_effect=SystemExit))
        with pytest.raises(SystemExit):
            process_one(Mock())
    assert read(path)["simulated_purchase"] is None
    assert process_one(Mock())
    assert read(path)["simulated_purchase"] == payload


def test_hash_rejects_consistent_rewrite():
    path = waiting()
    assert decide(path).status_code == 200
    key = path.split("/")[-1]
    with connect() as db, db.transaction():
        db.execute(
            """UPDATE runs SET tool_request=jsonb_set(tool_request,
            '{arguments,amount_cents}','1') WHERE run_id=%s""",
            (key,),
        )
        db.execute(
            """UPDATE tool_audit SET arguments=jsonb_set(arguments,'{amount_cents}','1'),
            result=jsonb_set(result,'{amount_cents}','1') WHERE run_id=%s""",
            (key,),
        )
    assert process_one(Mock())
    assert read(path)["error"] == "payload_changed"
    assert read(path)["simulated_purchase"] is None


def test_cancel_during_resume(monkeypatch):
    path = waiting()
    assert decide(path).status_code == 200
    original = approvals.execute

    def cancel_before_commit(db, key, expected):
        assert read(path)["status"] == "running"
        assert api.post(path + "/cancel", headers=buyer).status_code == 200
        original(db, key, expected)

    monkeypatch.setattr(approvals, "execute", cancel_before_commit)
    assert process_one(Mock())
    assert read(path)["status"] == "cancelled"
    assert read(path)["simulated_purchase"] is None


def test_conflicting_decisions():
    path = waiting()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(lambda choice: decide(path, choice), ["approve", "reject"])
        )
    assert sorted(r.status_code for r in responses) == [200, 409]
    accepted = next(r.json()["decision"] for r in responses if r.status_code == 200)
    assert read(path)["approval"]["decision"] == accepted
    if accepted == "approve":
        assert process_one(Mock())
        assert read(path)["simulated_purchase"] == payload
    else:
        assert read(path)["status"] == "rejected"
        assert read(path)["simulated_purchase"] is None
