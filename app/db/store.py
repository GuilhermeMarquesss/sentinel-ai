import os
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def connect():
    return psycopg.connect(
        os.environ["DATABASE_URL"],
        autocommit=True,
        row_factory=dict_row,
        connect_timeout=5,
        prepare_threshold=0,
    )


def migrate():
    with connect() as db, db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(719301)")
        db.execute("CREATE TABLE IF NOT EXISTS migrations (name text PRIMARY KEY)")
        for script in sorted(Path(__file__).parent.glob("[0-9]*.sql")):
            if db.execute(
                "INSERT INTO migrations VALUES (%s) ON CONFLICT DO NOTHING RETURNING name",
                (script.name,),
            ).fetchone():
                db.execute(script.read_text(encoding="utf8"), prepare=False)
    with connect() as db:
        PostgresSaver(db).setup()


def create_run(
    prompt: str,
    retrieval: dict | None = None,
    tool_request: dict | None = None,
    role: str = "reader",
) -> UUID:
    run_id = uuid4()
    with connect() as db:
        db.execute(
            "INSERT INTO runs(run_id,prompt,retrieval,tool_request,tool_role) VALUES (%s,%s,%s,%s,%s)",
            (
                run_id,
                prompt,
                Jsonb(retrieval) if retrieval is not None else None,
                Jsonb(tool_request) if tool_request else None,
                role,
            ),
        )
    return run_id


def get_run(run_id: UUID):
    with connect() as db:
        return db.execute(
            """SELECT r.run_id,status,
            COALESCE((SELECT jsonb_agg(jsonb_build_object('metric',metric,'score',score) ORDER BY metric)
                FROM evaluation_results WHERE run_id=r.run_id),'[]') AS evaluations,output,r.error,evidence,t.result AS tool_result,
            CASE WHEN a.run_id IS NOT NULL THEN jsonb_build_object(
                'payload_hash',a.payload_hash,'expires_at',a.expires_at,
                'decision',a.decision,'actor',a.actor,'decided_at',a.decided_at) END AS approval,
            p.payload AS simulated_purchase,
            COALESCE((SELECT jsonb_agg(jsonb_build_object('event',event,'actor',actor,'occurred_at',occurred_at)
                ORDER BY event_id) FROM approval_events WHERE run_id=r.run_id),'[]') AS approval_events
            FROM runs r LEFT JOIN tool_audit t USING(run_id)
            LEFT JOIN approvals a USING(run_id)
            LEFT JOIN simulated_purchases p USING(run_id) WHERE r.run_id=%s""",
            (run_id,),
        ).fetchone()


if __name__ == "__main__":
    migrate()
