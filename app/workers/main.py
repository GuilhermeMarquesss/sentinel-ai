import logging
import time

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg.types.json import Jsonb

from app.agents.models import Model, configured_model
from app.agents.workflow import workflow
from app.db.store import connect
from app.policies import approvals


def process_one(model: Model) -> bool:
    # Keep the session lock through checkpoint writes and the terminal update.
    with connect() as db:
        if approvals.expire_one(db):
            return True
        candidates = db.execute("""SELECT run_id FROM runs
            WHERE status IN ('queued','running') ORDER BY created_at,run_id LIMIT 64""")
        for candidate in candidates:
            run_id = candidate["run_id"]
            if db.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s,0)) AS acquired",
                (str(run_id),),
            ).fetchone()["acquired"]:
                break
        else:
            return False

        row = db.execute(
            """UPDATE runs SET status='running'
            WHERE run_id=%s AND status IN ('queued','running') RETURNING prompt,retrieval,tool_request""",
            (run_id,),
        ).fetchone()
        if row is None:
            return False

        graph = workflow(model, PostgresSaver(db), run_id)
        config = {"configurable": {"thread_id": str(run_id)}}
        snapshot = graph.get_state(config)
        if snapshot.interrupts:
            approved = db.execute(
                "SELECT payload_hash FROM approvals WHERE run_id=%s AND decision='approve'",
                (run_id,),
            ).fetchone()
            if not approved:
                approvals.suspend(
                    db,
                    run_id,
                    snapshot.values["payload_hash"],
                    snapshot.values.get("evidence", []),
                )
                return True
            state = graph.invoke(
                Command(resume=approved["payload_hash"]), config, durability="sync"
            )
        elif snapshot.next:
            state = graph.invoke(None, config, durability="sync")
        elif snapshot.values:
            state = snapshot.values
        else:
            state = graph.invoke(row, config, durability="sync")

        if state.get("__interrupt__"):
            approvals.suspend(
                db, run_id, state["payload_hash"], state.get("evidence", [])
            )
            return True
        if state.get("approved_hash"):
            approvals.execute(db, run_id, state["approved_hash"])
            return True
        status = "failed" if state.get("error") else "completed"
        db.execute(
            """UPDATE runs SET status=%s, output=%s, error=%s,evidence=%s
                      WHERE run_id=%s AND status='running'""",
            (
                status,
                state.get("output"),
                state.get("error"),
                Jsonb(state.get("evidence", [])),
                run_id,
            ),
        )
        return True


if __name__ == "__main__":
    logging.getLogger("app.observability.tracing").setLevel(logging.INFO)
    model = configured_model()
    while True:
        try:
            if not process_one(model):
                time.sleep(0.5)
        except psycopg.OperationalError:
            logging.getLogger(__name__).warning("Database unavailable, retrying")
            time.sleep(3)
