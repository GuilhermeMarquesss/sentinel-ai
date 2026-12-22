ALTER TABLE runs ADD COLUMN retrieval jsonb;
ALTER TABLE runs ADD COLUMN evidence jsonb NOT NULL DEFAULT '[]';
CREATE TABLE documents (
    document_id uuid PRIMARY KEY,
    source text NOT NULL,
    category text NOT NULL,
    media_type text NOT NULL,
    content text NOT NULL,
    sha256 text NOT NULL,
    encoder text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(source, category, media_type, sha256, encoder)
);
CREATE INDEX documents_category ON documents(category, source);
CREATE TABLE chunks (
    document_id uuid REFERENCES documents,
    start_offset integer CHECK (start_offset >= 0),
    end_offset integer NOT NULL CHECK (end_offset > start_offset),
    embedding vector(384) NOT NULL,
    PRIMARY KEY (document_id, start_offset)
);
