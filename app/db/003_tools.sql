ALTER TABLE runs ADD COLUMN tool_request jsonb;
ALTER TABLE runs ADD COLUMN tool_role text NOT NULL DEFAULT 'reader'
    CHECK (tool_role IN ('reader', 'buyer'));
CREATE TABLE tool_audit (
    run_id uuid PRIMARY KEY REFERENCES runs,
    tool_name text NOT NULL CHECK (tool_name IN ('lookup_supplier','propose_purchase')),
    fingerprint text NOT NULL,
    arguments jsonb NOT NULL,
    result jsonb,
    error text,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((result IS NULL) <> (error IS NULL))
);
