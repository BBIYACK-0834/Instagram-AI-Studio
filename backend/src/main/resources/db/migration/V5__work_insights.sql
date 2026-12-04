CREATE TABLE studio_work_read_codes (
    account_id text PRIMARY KEY REFERENCES instagram_accounts(instagram_id) ON DELETE CASCADE,
    owner_id uuid NOT NULL REFERENCES studio_users(id) ON DELETE CASCADE,
    token_hash bytea NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL
);
