ALTER TABLE studio_runs ADD COLUMN source text NOT NULL DEFAULT 'STUDIO';

CREATE TABLE studio_work_codes (
    token_hash bytea PRIMARY KEY,
    account_id text NOT NULL,
    owner_id uuid NOT NULL,
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz,
    FOREIGN KEY (account_id, owner_id) REFERENCES studio_automation(account_id, owner_id) ON DELETE CASCADE
);
CREATE INDEX studio_work_codes_account ON studio_work_codes(owner_id, account_id);
CREATE INDEX studio_work_codes_expiry ON studio_work_codes(expires_at);

CREATE TABLE studio_work_images (
    run_id uuid PRIMARY KEY REFERENCES studio_runs(id) ON DELETE CASCADE,
    jpeg bytea NOT NULL CHECK (length(jpeg) BETWEEN 4 AND 4194304)
);
