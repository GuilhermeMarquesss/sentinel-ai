ALTER TABLE runs DROP CONSTRAINT runs_status_check;
ALTER TABLE runs ADD CONSTRAINT runs_status_check CHECK (
    status IN ('queued','running','awaiting_approval','completed','failed','rejected','cancelled')
);

CREATE TABLE approvals (
    run_id uuid PRIMARY KEY REFERENCES runs,
    payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '15 minutes'),
    decision text CHECK (decision IN ('approve','reject')),
    actor text,
    decided_at timestamptz,
    idempotency_key text UNIQUE,
    UNIQUE (run_id, payload_hash, decision),
    CHECK (num_nonnulls(decision, actor, decided_at, idempotency_key) IN (0,4)),
    CHECK (decided_at < expires_at)
);
CREATE INDEX pending_expiry ON approvals(expires_at) WHERE decision IS NULL;

CREATE TABLE simulated_purchases (
    run_id uuid PRIMARY KEY,
    payload_hash text NOT NULL,
    decision text NOT NULL DEFAULT 'approve' CHECK (decision = 'approve'),
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (run_id, payload_hash, decision)
        REFERENCES approvals(run_id, payload_hash, decision)
);

CREATE TABLE approval_events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs,
    event text NOT NULL,
    actor text NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX approval_history ON approval_events(run_id,event_id);
