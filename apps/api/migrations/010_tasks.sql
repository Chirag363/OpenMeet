-- Whom the main agent can give work to. Each has its own instructions, tools, and limits.
CREATE TABLE specialists (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    -- 'code' works on a repository in the separate coding service. 'temporary' is the pattern for agents made for one task.
    kind text NOT NULL CHECK (kind IN ('tools', 'code', 'temporary')),
    name text NOT NULL,
    purpose text NOT NULL,  -- The main agent chooses by this.
    instructions text NOT NULL,
    tools text[] NOT NULL DEFAULT '{}',
    repository text NOT NULL DEFAULT '',
    minutes integer NOT NULL DEFAULT 10 CHECK (minutes BETWEEN 1 AND 120),
    max_tokens integer NOT NULL DEFAULT 300000 CHECK (max_tokens BETWEEN 10000 AND 5000000),
    enabled boolean NOT NULL DEFAULT true
);
CREATE UNIQUE INDEX specialists_name ON specialists (lower(name));
CREATE UNIQUE INDEX specialists_temporary ON specialists (kind) WHERE kind = 'temporary';

INSERT INTO specialists (kind, name, purpose, instructions, tools, minutes) VALUES
('tools', 'Work apps', 'Tickets and messages in Slack, Jira, Linear, and GitHub',
 'Turn what was asked into clear tickets and messages. First look for one that already covers it, and say so instead of drafting a second one. Draft one ticket for each separate piece of work, and write it for someone who was not in the meeting.',
 '{issues,messages,apps,documents}', 10),
('tools', 'Research', 'Looks things up on the web, in documents, and in connected apps, and reports back',
 'Find out what was asked, and compare more than one source when it matters. Say where each fact comes from and how recent it is. Say plainly what you could not find.',
 '{web,documents,apps}', 10),
('code', 'Website', 'Changes the text, images, and code of the website, and comes back with a preview',
 'Make the smallest change that does what was asked. Follow the style of the code around it, and run the checks the project has.',
 '{}', 30),
('temporary', 'Temporary agents', 'Takes on a task that fits no other agent, and ends with it',
 'Do only what the task asks for.',
 '{web,documents,apps,issues,messages,servers}', 10);

-- Work that goes on in the background, whoever does it: one of OpenMeet's own agents, the coding service, or an
-- outside agent that reports its own.
CREATE TABLE tasks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    meeting_id uuid REFERENCES meetings(id) ON DELETE CASCADE,
    runner text NOT NULL CHECK (runner IN ('openmeet', 'code', 'agent')),
    agent_id text NOT NULL,  -- 'openmeet', or the outside agent.
    agent text NOT NULL,
    specialist jsonb,        -- Its instructions, tools, and limits when it was asked. Null for an outside agent.
    title text NOT NULL,
    request text NOT NULL,
    asked_by text NOT NULL DEFAULT '',  -- The name in the call, which proves nothing.
    in_call boolean NOT NULL,           -- People in the call know about it.
    private boolean NOT NULL DEFAULT false,  -- It drew on something only the operator may see.
    captions jsonb NOT NULL DEFAULT '[]',
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'waiting', 'review', 'done', 'failed', 'stopped')),
    approved boolean NOT NULL DEFAULT false,  -- The operator approved the change under review.
    log jsonb NOT NULL DEFAULT '[]',          -- Progress, questions, answers, and changes, in order.
    seen integer NOT NULL DEFAULT 0,          -- How much of the log the worker has read.
    result text NOT NULL DEFAULT '',
    link text NOT NULL DEFAULT '',
    preview text NOT NULL DEFAULT '',
    state jsonb NOT NULL DEFAULT '{}',        -- What the coding service needs to carry on.
    tokens integer NOT NULL DEFAULT 0,
    attempts integer NOT NULL DEFAULT 0,
    key text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (agent_id, key)
);
CREATE INDEX tasks_created ON tasks (created_at DESC);
CREATE INDEX tasks_meeting ON tasks (meeting_id);

ALTER TABLE actions ADD COLUMN task_id uuid REFERENCES tasks(id) ON DELETE SET NULL;
