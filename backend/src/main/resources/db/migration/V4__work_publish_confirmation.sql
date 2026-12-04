ALTER TABLE studio_work_codes
    ADD COLUMN allow_publish boolean NOT NULL DEFAULT false,
    ADD COLUMN draft_id uuid REFERENCES studio_runs(id) ON DELETE CASCADE,
    ADD COLUMN approval_hash bytea UNIQUE,
    ADD COLUMN approval_expires_at timestamptz,
    ADD COLUMN requested_publish_at timestamptz;
