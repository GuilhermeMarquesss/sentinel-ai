from hashlib import sha256
from uuid import uuid4

from app.db.store import connect
from app.retrieval import encoder
from app.retrieval.contracts import Document, Filters, Receipt


def spans(text: str):
    """Bound input even for dense text. Preserve original Unicode offsets."""
    start = 0
    while start < len(text):
        end = min(start + 240, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start + 160, end)
            if boundary >= 0:
                end = boundary
        if text[start:end].strip():
            yield start, end
        if end == len(text):
            break
        start = end - 32


def ingest(doc: Document) -> Receipt:
    digest = sha256(doc.content.encode()).hexdigest()
    offsets = list(spans(doc.content))
    vectors = encoder.embed([doc.content[a:b] for a, b in offsets])
    with connect() as db, db.transaction():
        row = db.execute(
            """INSERT INTO documents(document_id,source,category,media_type,content,sha256,encoder)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (source,category,media_type,sha256,encoder)
            DO UPDATE SET source=excluded.source RETURNING document_id""",
            (
                uuid4(),
                doc.source,
                doc.category,
                doc.media_type,
                doc.content,
                digest,
                encoder.ENCODER,
            ),
        ).fetchone()
        key = row["document_id"]
        with db.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO chunks VALUES (%s,%s,%s,%s::vector)
                ON CONFLICT DO NOTHING""",
                [(key, a, b, v) for (a, b), v in zip(offsets, vectors, strict=True)],
            )
    return Receipt(document_id=key, sha256=digest, chunks=len(offsets))


def search(prompt: str, filters: Filters) -> list[dict]:
    (vector,) = encoder.embed([prompt])
    with connect() as db:
        return db.execute(
            """
            SELECT document_id::text, source, category, sha256, encoder, start_offset, end_offset,
                   substring(content FROM start_offset+1 FOR end_offset-start_offset) AS quote,
                   1 - (embedding <=> %(vector)s::vector) AS score
            FROM chunks JOIN documents USING(document_id)
            WHERE encoder = %(encoder)s
              AND (%(source)s::text IS NULL OR source = %(source)s)
              AND (%(category)s::text IS NULL OR category = %(category)s)
              AND (embedding <=> %(vector)s::vector) <= 0.65
            ORDER BY score DESC, document_id, start_offset LIMIT %(top_k)s
        """,
            {**filters.model_dump(), "vector": vector, "encoder": encoder.ENCODER},
        ).fetchall()
