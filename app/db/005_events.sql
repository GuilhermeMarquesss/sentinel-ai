CREATE TABLE run_events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs,
    kind text NOT NULL CHECK (kind IN ('status','span')),
    details jsonb NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX run_timeline ON run_events(run_id,event_id);
CREATE INDEX recent_runs ON runs(created_at DESC,run_id);

-- Existing runs get one snapshot. Do not fabricate historical transitions.
INSERT INTO run_events(run_id,kind,details)
SELECT run_id,'status',jsonb_build_object('status',status,'snapshot',true) FROM runs;

CREATE FUNCTION emit_run_status() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='INSERT' OR OLD.status IS DISTINCT FROM NEW.status THEN
        INSERT INTO run_events(run_id,kind,details)
        VALUES (NEW.run_id,'status',jsonb_build_object('status',NEW.status));
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER record_status AFTER INSERT OR UPDATE OF status ON runs
    FOR EACH ROW EXECUTE FUNCTION emit_run_status();

CREATE TABLE evaluation_results (
    run_id uuid REFERENCES runs,
    metric text NOT NULL,
    score double precision NOT NULL CHECK (score BETWEEN 0 AND 1),
    PRIMARY KEY(run_id,metric)
);
