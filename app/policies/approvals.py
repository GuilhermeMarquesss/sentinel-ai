import json
from hashlib import sha256
from uuid import UUID

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from app.db.store import connect
from app.tools.contracts import Proposal, PurchaseCall


class Conflict(Exception):
    pass


def digest(run_id: UUID, payload: dict) -> str:
    envelope = {
        "run_id": str(run_id),
        "action": "simulate_purchase",
        "payload": payload,
    }
    canonical = json.dumps(
        envelope, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return sha256(canonical.encode()).hexdigest()


def event(db, key, name, actor="worker"):
    db.execute(
        "INSERT INTO approval_events(run_id,event,actor) VALUES (%s,%s,%s)",
        (key, name, actor),
    )


def lock_run(db, key):
    row = db.execute(
        "SELECT status FROM runs WHERE run_id=%s FOR UPDATE", (key,)
    ).fetchone()
    if not row:
        raise Conflict("run_not_found")
    return row["status"]


def current_payload(db, key):
    row = db.execute(
        """SELECT r.tool_request,t.arguments,t.result FROM runs r
        JOIN tool_audit t USING(run_id)
        WHERE run_id=%s AND r.tool_role='buyer' AND t.tool_name='propose_purchase'
        AND t.error IS NULL FOR UPDATE OF t""",
        (key,),
    ).fetchone()
    if not row:
        return None
    try:
        requested = PurchaseCall.model_validate(
            row["tool_request"]
        ).arguments.model_dump()
        proposed = Proposal.model_validate(row["result"]).model_dump(exclude={"status"})
    except ValidationError:
        return None
    if requested != proposed or requested != row["arguments"]:
        return None
    return proposed


def fail(db, key, reason):
    db.execute(
        "UPDATE runs SET status='failed',error=%s WHERE run_id=%s", (reason, key)
    )
    event(db, key, reason)


def suspend(db, key, expected, evidence):
    with db.transaction():
        if lock_run(db, key) != "running":
            return
        payload = current_payload(db, key)
        if not payload or digest(key, payload) != expected:
            fail(db, key, "payload_changed")
            return
        db.execute(
            "INSERT INTO approvals(run_id,payload_hash) VALUES (%s,%s)", (key, expected)
        )
        db.execute(
            "UPDATE runs SET status='awaiting_approval',evidence=%s WHERE run_id=%s",
            (Jsonb(evidence), key),
        )
        event(db, key, "requested")


def expire_one(db):
    with db.transaction():
        row = db.execute("""SELECT run_id FROM runs JOIN approvals USING(run_id)
            WHERE status='awaiting_approval' AND decision IS NULL AND expires_at<=now()
            ORDER BY expires_at LIMIT 1 FOR UPDATE OF runs SKIP LOCKED""").fetchone()
        if row:
            fail(db, row["run_id"], "approval_expired")
        return bool(row)


def decide(key: UUID, decision: str, expected: str, token: str, actor: str):
    try:
        with connect() as db, db.transaction():
            status = lock_run(db, key)
            row = db.execute(
                "SELECT * FROM approvals WHERE run_id=%s FOR UPDATE", (key,)
            ).fetchone()
            if not row or row["payload_hash"] != expected:
                raise Conflict("approval_mismatch")
            if row["decision"]:
                if (row["actor"], row["decision"], row["idempotency_key"]) == (
                    actor,
                    decision,
                    token,
                ):
                    return
                raise Conflict("decision_conflict")
            if status != "awaiting_approval":
                raise Conflict("approval_closed")
            payload = current_payload(db, key)
            if not payload or digest(key, payload) != expected:
                fail(db, key, "payload_changed")
                reason = "payload_changed"
            elif db.execute(
                """WITH stamp AS (SELECT clock_timestamp() AS ts)
                UPDATE approvals SET decision=%s, actor=%s,idempotency_key=%s,decided_at=stamp.ts
                FROM stamp WHERE run_id=%s AND stamp.ts<expires_at RETURNING run_id""",
                (decision, actor, token, key),
            ).fetchone():
                target = "queued" if decision == "approve" else "rejected"
                db.execute("UPDATE runs SET status=%s WHERE run_id=%s", (target, key))
                event(db, key, decision, actor)
                return
            else:
                fail(db, key, "approval_expired")
                reason = "approval_expired"
    except UniqueViolation as exc:
        raise Conflict("idempotency_conflict") from exc
    # Commit the terminal failure before reporting the conflict.
    raise Conflict(reason)


def cancel(key: UUID):
    with connect() as db, db.transaction():
        status = lock_run(db, key)
        if status == "cancelled":
            return
        if status not in {"queued", "running", "awaiting_approval"}:
            raise Conflict("run_closed")
        db.execute("UPDATE runs SET status='cancelled' WHERE run_id=%s", (key,))
        event(db, key, "cancelled", "buyer")


def execute(db, key, expected):
    """Commit the simulated action, terminal status and event as a single unit."""
    with db.transaction():
        if lock_run(db, key) != "running":
            return
        payload = current_payload(db, key)
        if not payload or digest(key, payload) != expected:
            fail(db, key, "payload_changed")
            return
        inserted = db.execute(
            """INSERT INTO simulated_purchases(run_id,payload_hash,payload)
            SELECT run_id,payload_hash,%s FROM approvals
            WHERE run_id=%s AND payload_hash=%s AND decision='approve'
            AND expires_at>clock_timestamp() RETURNING run_id""",
            (Jsonb(payload), key, expected),
        ).fetchone()
        if not inserted:
            fail(db, key, "approval_expired")
            return
        db.execute(
            """UPDATE runs SET status='completed',output='Simulated purchase recorded. No payment was made.'
                   WHERE run_id=%s""",
            (key,),
        )
        event(db, key, "simulated_purchase")
