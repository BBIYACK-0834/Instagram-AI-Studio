CREATE TABLE studio_automation (
    account_id text NOT NULL,
    owner_id uuid NOT NULL REFERENCES studio_users(id) ON DELETE CASCADE,
    config jsonb NOT NULL DEFAULT '{}',
    next_run_at timestamptz,
    PRIMARY KEY (account_id, owner_id)
);

CREATE TABLE studio_evidence (
    id uuid PRIMARY KEY,
    account_id text NOT NULL,
    owner_id uuid NOT NULL,
    title text NOT NULL,
    url text NOT NULL,
    category text NOT NULL,
    kind text NOT NULL,
    notes text NOT NULL,
    observed_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (account_id, owner_id) REFERENCES studio_automation(account_id, owner_id) ON DELETE CASCADE,
    UNIQUE (account_id, owner_id, url, title)
);

CREATE TABLE studio_runs (
    id uuid PRIMARY KEY,
    account_id text NOT NULL,
    owner_id uuid NOT NULL,
    format text NOT NULL,
    mode text NOT NULL,
    state text NOT NULL,
    brand jsonb NOT NULL,
    evidence jsonb NOT NULL,
    history jsonb NOT NULL,
    plan jsonb,
    assets jsonb,
    review jsonb,
    feedback jsonb,
    selected_pages jsonb NOT NULL DEFAULT '[]',
    container_id text,
    media_id text,
    publish_at timestamptz,
    published_at timestamptz,
    finished_at timestamptz,
    next_at timestamptz,
    lease_until timestamptz,
    error_code text,
    retry_stage text,
    attempts int NOT NULL DEFAULT 0,
    revision int NOT NULL DEFAULT 0,
    snapshot_index int NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (account_id, owner_id) REFERENCES studio_automation(account_id, owner_id) ON DELETE CASCADE
);

CREATE INDEX studio_runs_due_idx ON studio_runs(next_at) WHERE next_at IS NOT NULL;
CREATE INDEX studio_runs_owner_idx ON studio_runs(owner_id, account_id, created_at DESC);
CREATE UNIQUE INDEX studio_runs_media_idx ON studio_runs(account_id, media_id) WHERE media_id IS NOT NULL;

CREATE TABLE studio_run_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES studio_runs(id) ON DELETE CASCADE,
    state text NOT NULL,
    detail text,
    occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX studio_run_events_run_idx ON studio_run_events(run_id, id DESC);

CREATE TABLE studio_snapshots (
    run_id uuid NOT NULL REFERENCES studio_runs(id) ON DELETE CASCADE,
    age_hours int NOT NULL,
    collected_at timestamptz NOT NULL DEFAULT now(),
    metrics jsonb NOT NULL,
    evaluation jsonb NOT NULL,
    PRIMARY KEY(run_id, age_hours)
);

CREATE TABLE studio_usage (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES studio_users(id) ON DELETE CASCADE,
    account_id text NOT NULL,
    run_id uuid REFERENCES studio_runs(id) ON DELETE SET NULL,
    stage text NOT NULL,
    reserved_microusd bigint NOT NULL,
    input_tokens int,
    output_tokens int,
    image_count int,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX studio_usage_account_idx ON studio_usage(owner_id, account_id, created_at);
