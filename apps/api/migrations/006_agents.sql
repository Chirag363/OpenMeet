-- Outside agents. Each has its own token, stored only as a digest, and its own limits.
CREATE TABLE agents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL,
    owner text NOT NULL DEFAULT '',
    token_digest bytea NOT NULL UNIQUE,
    risk text NOT NULL CHECK (risk IN ('read_only', 'draft_write', 'sensitive_write')),
    visibility text NOT NULL CHECK (visibility IN ('private_only', 'call_shareable')),
    created_at timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz
);
CREATE UNIQUE INDEX agents_name ON agents (lower(name));  -- People call agents by name.

-- Which agent sent the bot. Null when the operator did.
ALTER TABLE meetings ADD COLUMN started_by uuid REFERENCES agents(id) ON DELETE SET NULL;

CREATE TABLE meeting_agents (
    meeting_id uuid NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    agent_id uuid NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    PRIMARY KEY (meeting_id, agent_id)
);

-- What agents asked to say, and what became of it. Names are copied so the record outlives the agent.
CREATE TABLE turns (
    id uuid PRIMARY KEY,
    meeting_id uuid NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    agent_id text NOT NULL,
    agent text NOT NULL,
    owner text NOT NULL,
    question text,
    text text NOT NULL,
    sources jsonb NOT NULL DEFAULT '[]',
    status text NOT NULL,
    key text,
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    UNIQUE (meeting_id, agent_id, key)
);
CREATE INDEX turns_meeting ON turns (meeting_id, created_at);
