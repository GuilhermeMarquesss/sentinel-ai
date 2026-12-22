import asyncio
import json
from hashlib import sha256
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import ValidationError

from app.db.store import connect
from app.tools import client
from app.tools.contracts import CALL, Call
from app.tools.server import SUPPLIERS

ALLOWED = {
    "reader": {"lookup_supplier"},
    "buyer": {"lookup_supplier", "propose_purchase"},
}


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate field")
    return obj


def authorize(raw: str, requested: Call, role: str) -> str | None:
    try:
        candidate = CALL.validate_python(
            json.loads(raw, object_pairs_hook=unique_object)
        )
    except (ValueError, TypeError, RecursionError):
        return "invalid_tool_call"
    if candidate.name not in ALLOWED.get(role, set()) or candidate != requested:
        return "tool_denied"
    supplier = SUPPLIERS.get(candidate.arguments.supplier_id)
    if not supplier or (candidate.name == "propose_purchase" and not supplier.active):
        return "supplier_unavailable"
    return None


def dispatch(run_id: UUID, raw: str) -> dict:
    # Serialize retries with a row lock. Only pure, bounded MCP calls run here.
    with connect() as db, db.transaction():
        row = db.execute(
            """SELECT tool_request,tool_role,status FROM runs
                            WHERE run_id=%s FOR UPDATE""",
            (run_id,),
        ).fetchone()
        if not row or not row["tool_request"]:
            return {"error": "tool_denied"}
        requested = CALL.validate_python(row["tool_request"])
        error = authorize(raw, requested, row["tool_role"])
        fingerprint = sha256(raw.encode()).hexdigest()
        previous = db.execute(
            "SELECT result,error,fingerprint FROM tool_audit WHERE run_id=%s", (run_id,)
        ).fetchone()
        if previous:
            if fingerprint != previous.pop("fingerprint"):
                return {"error": "tool_budget_exhausted"}
            return previous
        if row["status"] != "running":
            return {"error": "tool_denied"}
        result = None
        if not error:
            try:
                result = asyncio.run(client.invoke(requested))
            except TimeoutError:
                error = "tool_timeout"
            except (client.InvalidResult, ValidationError):
                error = "invalid_tool_result"
            except (ExceptionGroup, OSError, RuntimeError):
                # SDK task groups may wrap transport errors. Never expose their payloads.
                error = "tool_unavailable"
        db.execute(
            """INSERT INTO tool_audit(run_id,tool_name,arguments,result,error,fingerprint)
                      VALUES (%s,%s,%s,%s,%s,%s)""",
            (
                run_id,
                requested.name,
                Jsonb(requested.arguments.model_dump()),
                Jsonb(result) if result else None,
                error,
                fingerprint,
            ),
        )
        return {"result": result, "error": error}
