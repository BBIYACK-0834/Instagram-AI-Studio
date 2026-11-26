CREATE TABLE studio_users (
    id uuid PRIMARY KEY,
    login_instagram_id text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE instagram_accounts (
    instagram_id text PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES studio_users(id) ON DELETE CASCADE,
    username text NOT NULL,
    token_ciphertext text NOT NULL,
    token_issued_at timestamptz NOT NULL,
    token_expires_at timestamptz NOT NULL,
    needs_reconnect boolean NOT NULL DEFAULT false,
    connected_at timestamptz NOT NULL DEFAULT now(),
    CHECK (token_expires_at > token_issued_at)
);

CREATE INDEX instagram_accounts_owner_idx ON instagram_accounts (owner_id, connected_at);
CREATE INDEX instagram_accounts_refresh_idx ON instagram_accounts (token_expires_at) WHERE NOT needs_reconnect;
