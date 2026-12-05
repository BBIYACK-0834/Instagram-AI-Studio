ALTER TABLE instagram_accounts
    ALTER COLUMN token_expires_at DROP NOT NULL,
    ADD COLUMN meta_business_id text,
    ADD COLUMN meta_login_config_id text,
    ADD CONSTRAINT instagram_login_metadata CHECK (
        (meta_business_id IS NULL AND meta_login_config_id IS NULL AND token_expires_at IS NOT NULL)
        OR (meta_business_id IS NOT NULL AND meta_login_config_id IS NOT NULL)
    );
