import logging
from contextlib import contextmanager
from uuid import UUID

import psycopg
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import StatusCode
from psycopg.types.json import Jsonb

from app.db.store import connect

logger = logging.getLogger(__name__)
OPERATIONS = {"retrieval", "generation", "planning", "tool"}
COUNTERS = {"input_tokens", "output_tokens"}


def safe_details(span):
    attrs = span.attributes
    details = {
        "operation": span.name,
        "trace_id": format(span.context.trace_id, "032x"),
        "span_id": format(span.context.span_id, "016x"),
        "duration_ms": round((span.end_time - span.start_time) / 1_000_000, 3),
        "outcome": "error" if span.status.status_code == StatusCode.ERROR else "ok",
    }
    for key in COUNTERS:
        if type(attrs.get(key)) is int and attrs[key] >= 0:
            details[key] = attrs[key]
    if attrs.get("tool") in ("lookup_supplier", "propose_purchase"):
        details["tool"] = attrs["tool"]
    if "scores" in attrs:
        details["scores"] = [
            s for s in attrs["scores"] if type(s) in (float, int) and -1 <= s <= 1
        ][:5]
    return details


class LocalExporter(SpanExporter):
    def export(self, spans):
        for span in spans:
            if span.name not in OPERATIONS:
                continue
            key = UUID(span.attributes["run_id"])
            details = safe_details(span)
            try:
                with connect() as db, db.transaction():
                    # Allocate sequence numbers under the same lock as status updates.
                    db.execute("SET LOCAL lock_timeout='500ms'")
                    row = db.execute(
                        "SELECT status FROM runs WHERE run_id=%s FOR UPDATE", (key,)
                    ).fetchone()
                    if row and row["status"] == "running":
                        db.execute(
                            "INSERT INTO run_events(run_id,kind,details) VALUES (%s,'span',%s)",
                            (key, Jsonb(details)),
                        )
            except psycopg.Error:
                logger.warning("Telemetry storage unavailable")
                return SpanExportResult.FAILURE
            logger.info(
                "run=%s operation=%s outcome=%s duration_ms=%s",
                key,
                span.name,
                details["outcome"],
                details["duration_ms"],
            )
        return SpanExportResult.SUCCESS


provider = TracerProvider()
provider.add_span_processor(SimpleSpanProcessor(LocalExporter()))
tracer = provider.get_tracer("sentinel.workflow")


@contextmanager
def operation(run_id, name):
    with tracer.start_as_current_span(
        name,
        attributes={"run_id": str(run_id)},
        record_exception=False,
        set_status_on_exception=False,
    ) as span:
        try:
            yield span
        except BaseException:
            span.set_status(StatusCode.ERROR)
            raise


def usage(prompt_tokens, generated_tokens):
    span = trace.get_current_span()
    for key, value in (
        ("input_tokens", prompt_tokens),
        ("output_tokens", generated_tokens),
    ):
        if value is not None:
            span.set_attribute(key, value)
