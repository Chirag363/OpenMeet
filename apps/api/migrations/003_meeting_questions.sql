CREATE TABLE meeting_questions (
    meeting_id uuid NOT NULL,
    delivery_id text NOT NULL,
    question text NOT NULL,
    state text NOT NULL CHECK (state IN ('pending', 'answered', 'failed', 'interrupted', 'skipped_busy')),
    received_at timestamptz NOT NULL,
    PRIMARY KEY (meeting_id, delivery_id),
    FOREIGN KEY (meeting_id, delivery_id) REFERENCES utterances(meeting_id, delivery_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX meeting_questions_one_pending ON meeting_questions (meeting_id)
    WHERE state = 'pending';
