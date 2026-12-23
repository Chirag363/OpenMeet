-- Besides something to say, a turn can be a private note, an offer to share one, or work to show on screen.
ALTER TABLE turns ADD COLUMN kind text NOT NULL DEFAULT 'say' CHECK (kind IN ('say', 'note', 'offer', 'work'));
ALTER TABLE turns ADD COLUMN title text NOT NULL DEFAULT '';

-- Who answers for someone who stepped out, and within what limits.
ALTER TABLE meetings ADD COLUMN handover jsonb;

-- Private messages between the operator and an agent. People in the call never see them.
CREATE TABLE messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    meeting_id uuid NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    agent_id text NOT NULL,
    agent text NOT NULL,
    from_operator boolean NOT NULL,
    text text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX messages_meeting ON messages (meeting_id, created_at);
