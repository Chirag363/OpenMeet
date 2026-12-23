-- Signed-in browsers and apps. Each has its own token, stored only as a digest, and can be signed out alone.
CREATE TABLE operator_sessions (
    id uuid PRIMARY KEY,
    token_digest bytea NOT NULL UNIQUE,
    issuer bytea NOT NULL,  -- Marks the operator token it came from, so changing that token signs everyone out.
    device text NOT NULL,
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL
);
