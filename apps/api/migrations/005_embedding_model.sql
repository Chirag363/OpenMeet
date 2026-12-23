-- Vectors from different embedding models are not comparable, so each chunk records its model.
ALTER TABLE document_chunks ADD COLUMN embedding_model text NOT NULL DEFAULT 'text-embedding-3-small';
ALTER TABLE document_chunks ALTER COLUMN embedding_model DROP DEFAULT;
