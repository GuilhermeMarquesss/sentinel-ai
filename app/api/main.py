import os
import secrets
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg import Error
from pydantic import BaseModel, ConfigDict, Field

from app.api.events import UI, router
from app.db.store import create_run, get_run
from app.policies import approvals
from app.retrieval.contracts import Citation, Document, Filters, Receipt
from app.retrieval.encoder import EncoderUnavailable
from app.retrieval.service import ingest
from app.tools.contracts import Call, Proposal, Purchase, Supplier

app = FastAPI(title="Sentinel AI")
app.include_router(router)
app.mount("/assets", StaticFiles(directory=UI / "assets"), name="assets")


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    tool_request: Call | None = None
    retrieval: Filters | None = None
    prompt: str = Field(min_length=1, max_length=4000, pattern=r"^[^\x00]+$")


class RunCreated(BaseModel):
    run_id: UUID


class ApprovalView(BaseModel):
    payload_hash: str
    expires_at: datetime
    decision: Literal["approve", "reject"] | None
    actor: str | None
    decided_at: datetime | None


class Event(BaseModel):
    event: str
    actor: str
    occurred_at: datetime


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    decision: Literal["approve", "reject"]
    payload_hash: str = Field(pattern=r"^[a-f0-9]{64}$")


class Evaluation(BaseModel):
    metric: str
    score: float


class RunView(RunCreated):
    evaluations: list[Evaluation]
    approval: ApprovalView | None
    approval_events: list[Event]
    simulated_purchase: Purchase | None
    status: Literal[
        "queued",
        "running",
        "completed",
        "failed",
        "awaiting_approval",
        "rejected",
        "cancelled",
    ]
    output: str | None
    error: str | None
    tool_result: Supplier | Proposal | None = None
    evidence: list[Citation] = Field(default_factory=list)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": {"code": "invalid_request"}}, status_code=422)


@app.exception_handler(Error)
async def unavailable(request: Request, exc: Error):
    return JSONResponse({"detail": {"code": "database_unavailable"}}, status_code=503)


def require_token(header: str | None, variable: str):
    token = os.getenv(variable, "")
    if (
        not header
        or len(token) < 32
        or not secrets.compare_digest(header.encode(), ("Bearer " + token).encode())
    ):
        raise HTTPException(401, detail={"code": "invalid_credentials"})


@app.exception_handler(approvals.Conflict)
async def invalid_transition(request: Request, exc: approvals.Conflict):
    return JSONResponse(
        {"detail": {"code": str(exc)}},
        status_code=404 if str(exc) == "run_not_found" else 409,
    )


@app.post("/v1/runs", status_code=202)
def submit(
    body: RunRequest, authorization: str | None = Header(default=None)
) -> RunCreated:
    role = "reader"
    if authorization is not None:
        require_token(authorization, "BUYER_TOKEN")
        role = "buyer"
    return RunCreated(
        run_id=create_run(
            body.prompt,
            body.retrieval.model_dump() if body.retrieval else None,
            body.tool_request.model_dump() if body.tool_request else None,
            role,
        )
    )


@app.get("/v1/runs/{run_id}")
def read(run_id: UUID) -> RunView:
    row = get_run(run_id)
    if row is None:
        raise HTTPException(404, detail={"code": "run_not_found"})
    return RunView(**row)


@app.post("/v1/documents", status_code=201)
def add_document(body: Document) -> Receipt:
    try:
        return ingest(body)
    except EncoderUnavailable as exc:
        raise HTTPException(503, detail={"code": "encoder_unavailable"}) from exc


@app.post("/v1/runs/{run_id}/approval")
def approve(
    run_id: UUID,
    body: Decision,
    idempotency_key: str = Header(
        min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"
    ),
    authorization: str | None = Header(default=None),
) -> Decision:
    require_token(authorization, "APPROVER_TOKEN")
    actor = os.getenv("APPROVER_ID", "").strip()
    if (
        not actor
        or len(actor) > 80
        or os.getenv("APPROVER_TOKEN") == os.getenv("BUYER_TOKEN")
    ):
        raise HTTPException(403, detail={"code": "approver_unconfigured"})
    approvals.decide(run_id, body.decision, body.payload_hash, idempotency_key, actor)
    return body


@app.post("/v1/runs/{run_id}/cancel")
def cancel_run(
    run_id: UUID, authorization: str | None = Header(default=None)
) -> RunCreated:
    require_token(authorization, "BUYER_TOKEN")
    approvals.cancel(run_id)
    return RunCreated(run_id=run_id)
