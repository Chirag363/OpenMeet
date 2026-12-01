CREATE TABLE meetings (
    id uuid PRIMARY KEY,
    platform text NOT NULL,
    name text NOT NULL,
    url_digest bytea NOT NULL,
    agent_token_digest bytea NOT NULL,
    status text NOT NULL,
    provider_id uuid UNIQUE,
    reason text,
    provider_updated_at timestamptz,
    leave_requested boolean NOT NULL DEFAULT false,
    leave_accepted boolean NOT NULL DEFAULT false,
    knowledge_id uuid,
    summary jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX meetings_one_active ON meetings ((true))
    WHERE status NOT IN ('ended', 'failed');
CREATE INDEX meetings_created ON meetings (created_at DESC);

CREATE TABLE meeting_events (
    meeting_id uuid NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    delivery_id text NOT NULL,
    PRIMARY KEY (meeting_id, delivery_id)
);

CREATE TABLE utterances (
    meeting_id uuid NOT NULL,
    delivery_id text NOT NULL,
    speaker_id bigint NOT NULL,
    speaker text,
    text text NOT NULL,
    start_seconds double precision NOT NULL,
    end_seconds double precision,
    FOREIGN KEY (meeting_id, delivery_id) REFERENCES meeting_events(meeting_id, delivery_id) ON DELETE CASCADE,
    PRIMARY KEY (meeting_id, delivery_id)
);
CREATE INDEX utterances_time ON utterances (meeting_id, start_seconds, delivery_id);

CREATE TABLE answers (
    meeting_id uuid NOT NULL,
    delivery_id text NOT NULL,
    question text NOT NULL,
    answer text NOT NULL,
    sources jsonb NOT NULL DEFAULT '[]',
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (meeting_id, delivery_id) REFERENCES meeting_events(meeting_id, delivery_id) ON DELETE CASCADE,
    PRIMARY KEY (meeting_id, delivery_id)
);

CREATE TABLE jobs (
    kind text NOT NULL CHECK (kind IN ('summary', 'index_document')),
    target_id uuid NOT NULL,
    state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'running', 'done', 'failed')),
    attempts integer NOT NULL DEFAULT 0,
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_until timestamptz,
    lease_token uuid,
    error text,
    PRIMARY KEY (kind, target_id)
);
CREATE INDEX jobs_ready ON jobs (available_at) WHERE state IN ('queued', 'running');
