CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE knowledge_bases (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE meetings ADD FOREIGN KEY (knowledge_id) REFERENCES knowledge_bases(id) ON DELETE SET NULL;

CREATE TABLE documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    knowledge_id uuid NOT NULL REFERENCES knowledge_bases(id) ON DELETE CASCADE,
    filename text NOT NULL,
    contents bytea,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX documents_knowledge ON documents (knowledge_id, created_at);

CREATE TABLE document_chunks (
    document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    position integer NOT NULL,
    page integer,
    text text NOT NULL,
    embedding vector(1536) NOT NULL,
    PRIMARY KEY (document_id, position)
);
