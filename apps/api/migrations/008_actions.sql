-- Things that change something outside OpenMeet. Each waits here until the operator approves it.
CREATE TABLE actions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    meeting_id uuid REFERENCES meetings(id) ON DELETE CASCADE,  -- Null when drafted from the console.
    agent_id text NOT NULL,
    agent text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('issue', 'message', 'tool')),
    app text NOT NULL,
    fields jsonb NOT NULL,  -- Exactly what is sent, and what the operator sees.
    note text NOT NULL DEFAULT '',
    question text,
    status text NOT NULL DEFAULT 'awaiting_approval'
        CHECK (status IN ('awaiting_approval', 'running', 'done', 'failed', 'unconfirmed', 'rejected')),
    result text NOT NULL DEFAULT '',
    link text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX actions_created ON actions (created_at DESC);
CREATE INDEX actions_meeting ON actions (meeting_id);
-- Asking twice for the same thing makes one draft.
CREATE UNIQUE INDEX actions_same_draft
    ON actions (coalesce(meeting_id, '00000000-0000-0000-0000-000000000000'), agent_id, app, md5(fields::text))
    WHERE status = 'awaiting_approval';

-- Who a spoken name means in each app.
CREATE TABLE people (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL,
    aliases text NOT NULL DEFAULT '',  -- Other names people use, separated by commas.
    email text NOT NULL DEFAULT '',    -- Finds them in Jira and Linear.
    github text NOT NULL DEFAULT '',
    slack text NOT NULL DEFAULT ''     -- Member ID.
);
CREATE UNIQUE INDEX people_name ON people (lower(name));

-- The operator's own MCP servers. The address and token are encrypted, because some addresses contain a key.
CREATE TABLE tool_servers (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL,
    address text NOT NULL,  -- For display, without the query.
    secret bytea NOT NULL,
    tools jsonb NOT NULL DEFAULT '[]'
);
CREATE UNIQUE INDEX tool_servers_name ON tool_servers (lower(name));

-- Work asked of OpenMeet goes to an outside agent in the call that takes it.
ALTER TABLE agents ADD COLUMN takes_tasks boolean NOT NULL DEFAULT true;
