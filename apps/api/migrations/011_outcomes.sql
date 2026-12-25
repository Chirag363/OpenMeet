-- What a meeting led to. Who said it and when come from the saved captions, never from the model.
CREATE TABLE outcomes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    meeting_id uuid NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('decision', 'commitment', 'question', 'risk')),
    topic text NOT NULL DEFAULT '',
    text text NOT NULL,
    said_by text NOT NULL DEFAULT '',
    at_seconds double precision,
    quote text NOT NULL DEFAULT '',
    owner text NOT NULL DEFAULT '',  -- Who took on a commitment.
    due text NOT NULL DEFAULT '',    -- In the words they used.
    replaces uuid REFERENCES outcomes(id) ON DELETE SET NULL,  -- What an earlier meeting said about the same thing.
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done')),
    note text NOT NULL DEFAULT '',   -- How far it is, or how we know that it is finished.
    closed_in uuid REFERENCES meetings(id) ON DELETE SET NULL,  -- The meeting where someone said it is finished.
    -- The work that finishes a commitment: a ticket or a task of ours, or any other link.
    action_id uuid REFERENCES actions(id) ON DELETE SET NULL,
    task_id uuid REFERENCES tasks(id) ON DELETE SET NULL,
    link text NOT NULL DEFAULT '',
    checked_at timestamptz,
    watch boolean NOT NULL DEFAULT true,     -- False once the operator disagreed with a check.
    touched boolean NOT NULL DEFAULT false,  -- The operator changed it, so a new summary leaves it alone.
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX outcomes_meeting ON outcomes (meeting_id);
CREATE INDEX outcomes_replaces ON outcomes (replaces);
