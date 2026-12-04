CREATE TABLE sns_naver_connections (
    owner_id uuid PRIMARY KEY REFERENCES studio_users(id) ON DELETE CASCADE,
    blog_id text NOT NULL,
    token_hash bytea NOT NULL UNIQUE,
    seen_at timestamptz
);

CREATE TABLE sns_naver_posts (
    id uuid PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES studio_users(id) ON DELETE CASCADE,
    title text NOT NULL,
    body text NOT NULL,
    image bytea,
    image_type text,
    blog_id text,
    publish_at timestamptz,
    state text NOT NULL DEFAULT 'DRAFT'
        CHECK (state IN ('DRAFT','QUEUED','RUNNING','RESERVED','FAILED','CHECK_REQUIRED')),
    lease_until timestamptz,
    submitting boolean NOT NULL DEFAULT false,
    error_code text,
    updated_at timestamptz NOT NULL DEFAULT now(),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sns_naver_posts_owner ON sns_naver_posts(owner_id, created_at DESC);
CREATE UNIQUE INDEX sns_naver_posts_timeslot ON sns_naver_posts(owner_id, blog_id, title, publish_at)
    WHERE state IN ('QUEUED','RUNNING','RESERVED','CHECK_REQUIRED');
