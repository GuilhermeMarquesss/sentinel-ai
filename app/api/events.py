import asyncio
import json
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.db.store import connect

router = APIRouter()
UI = Path(__file__).resolve().parents[2] / "ui"
TERMINAL = {"completed", "failed", "cancelled", "rejected"}


@router.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(
        UI / "index.html",
        headers={
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        },
    )


@router.get("/v1/runs")
def recent():
    with connect() as db:
        return db.execute("""SELECT r.run_id,r.status,r.created_at,t.tool_name
            FROM runs r LEFT JOIN tool_audit t USING(run_id)
            ORDER BY created_at DESC,run_id LIMIT 30""").fetchall()


def page(run_id, cursor):
    with connect() as db:
        return db.execute(
            """SELECT r.status,e.event_id,e.kind,e.occurred_at,e.details
            FROM runs r LEFT JOIN run_events e ON r.run_id=e.run_id AND e.event_id>%s
            WHERE r.run_id=%s ORDER BY e.event_id LIMIT 100""",
            (cursor, run_id),
        ).fetchall()


async def stream(request, run_id, cursor, rows):
    idle = 0
    while rows and not await request.is_disconnected():
        for row in rows:
            if row["event_id"] is None:
                break
            cursor = row["event_id"]
            data = {
                "kind": row["kind"],
                "at": row["occurred_at"].isoformat(),
                **row["details"],
            }
            yield f"id: {cursor}\nevent: progress\ndata: {json.dumps(data)}\n\n"
        if len(rows) < 100:
            if rows[0]["status"] in TERMINAL:
                yield "event: end\ndata: {}\n\n"
                return
            idle += 1
            if idle % 20 == 0:
                yield ": keepalive\n\n"
            await asyncio.sleep(0.5)
        rows = await run_in_threadpool(page, run_id, cursor)


@router.get("/v1/runs/{run_id}/events", response_class=StreamingResponse)
async def events(
    request: Request,
    run_id: UUID,
    last_event_id: int = Header(0, ge=0, le=9223372036854775807),
):
    rows = await run_in_threadpool(page, run_id, last_event_id)
    if not rows:
        raise HTTPException(404, detail={"code": "run_not_found"})
    return StreamingResponse(
        stream(request, run_id, last_event_id, rows),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
