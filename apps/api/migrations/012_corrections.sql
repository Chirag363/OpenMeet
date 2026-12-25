-- The operator corrects or removes what the model wrote down, and another summary of the meeting respects that.
ALTER TABLE outcomes ADD COLUMN written text NOT NULL DEFAULT '';  -- What the model wrote, once it was corrected.

CREATE TABLE removed_outcomes (
    meeting_id uuid NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    kind text NOT NULL,
    at_seconds double precision,
    text text NOT NULL
);
CREATE INDEX removed_outcomes_meeting ON removed_outcomes (meeting_id);
