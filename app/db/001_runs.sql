CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE runs (
    run_id uuid PRIMARY KEY,
    prompt text NOT NULL CHECK (length(prompt) BETWEEN 1 AND 4000),
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','completed','failed')),
    output text,
    error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((status = 'completed') = (output IS NOT NULL)),
    CHECK ((status = 'failed') = (error IS NOT NULL))
);
CREATE INDEX pending_runs ON runs(created_at, run_id) WHERE status IN ('queued','running');
