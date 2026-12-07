CREATE TABLE studio_work_site_connections (
    site_subject text PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES studio_users(id) ON DELETE CASCADE,
    account_id text NOT NULL REFERENCES instagram_accounts(instagram_id) ON DELETE CASCADE,
    connected_at timestamptz NOT NULL DEFAULT now()
);
