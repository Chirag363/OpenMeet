import json
from uuid import UUID

from openmeet_api.jobs.queue import enqueue, finish


class KnowledgeStore:
    def __init__(self, db):
        self.db = db

    async def list_bases(self):
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                """SELECT k.id, k.name, k.allow_spoken_answers, count(d.id)::int AS document_count,
                          count(d.id) FILTER (WHERE j.state = 'done')::int AS ready_count,
                          count(d.id) FILTER (WHERE j.state IN ('queued', 'running'))::int AS pending_count
                   FROM knowledge_bases k LEFT JOIN documents d ON d.knowledge_id = k.id
                   LEFT JOIN jobs j ON j.kind = 'index_document' AND j.target_id = d.id
                   GROUP BY k.id ORDER BY k.created_at DESC"""
            )).fetchall()

    async def create_base(self, name: str, allow_spoken_answers: bool = False):
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                """INSERT INTO knowledge_bases (name, allow_spoken_answers) VALUES (%s, %s)
                   RETURNING id, name, allow_spoken_answers""", (name, allow_spoken_answers),
            )).fetchone()

    async def ready(self, knowledge_id: UUID, *, for_speech: bool = False) -> bool:
        async with self.db.transaction() as conn:
            return await self.has_indexed_documents(conn, knowledge_id, for_speech=for_speech)

    @staticmethod
    async def has_indexed_documents(conn, knowledge_id: UUID, *, for_speech: bool = False) -> bool:
        row = await (await conn.execute(
            """SELECT 1 FROM document_chunks c JOIN documents d ON c.document_id = d.id
               JOIN knowledge_bases k ON k.id = d.knowledge_id
               WHERE k.id = %s AND (NOT %s OR k.allow_spoken_answers) LIMIT 1""", (knowledge_id, for_speech),
        )).fetchone()
        return row is not None

    async def set_spoken_answers(self, knowledge_id: UUID, allowed: bool):
        async with self.db.transaction() as conn:
            await conn.execute("SELECT id FROM knowledge_bases WHERE id = %s FOR UPDATE", (knowledge_id,))
            if await self.in_use(conn, knowledge_id):
                return None
            return (await conn.execute(
                "UPDATE knowledge_bases SET allow_spoken_answers = %s WHERE id = %s", (allowed, knowledge_id),
            )).rowcount

    async def upload(self, knowledge_id: UUID, filename: str, contents: bytes):
        async with self.db.transaction() as conn:
            result = await (await conn.execute(
                """INSERT INTO documents (knowledge_id, filename, contents)
                   SELECT id, %s, %s FROM knowledge_bases WHERE id = %s RETURNING id""",
                (filename, contents, knowledge_id),
            )).fetchone()
            if result:
                await enqueue(conn, "index_document", result["id"])
            return result

    async def documents(self, knowledge_id: UUID):
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                """SELECT d.id, d.filename, j.state AS status, j.error
                   FROM documents d JOIN jobs j ON j.kind = 'index_document' AND j.target_id = d.id
                   WHERE d.knowledge_id = %s ORDER BY d.created_at DESC""", (knowledge_id,),
            )).fetchall()

    async def delete_base(self, knowledge_id: UUID):
        async with self.db.transaction() as conn:
            await conn.execute("SELECT id FROM knowledge_bases WHERE id = %s FOR UPDATE", (knowledge_id,))
            if await self.in_use(conn, knowledge_id):
                return None
            await conn.execute(
                """DELETE FROM jobs WHERE kind = 'index_document'
                   AND target_id IN (SELECT id FROM documents WHERE knowledge_id = %s)""", (knowledge_id,),
            )
            return (await conn.execute("DELETE FROM knowledge_bases WHERE id = %s", (knowledge_id,))).rowcount

    @staticmethod
    async def in_use(conn, knowledge_id: UUID):
        return await (await conn.execute(
            "SELECT 1 FROM meetings WHERE knowledge_id = %s AND status NOT IN ('ended', 'failed')",
            (knowledge_id,),
        )).fetchone() is not None

    async def delete_document(self, knowledge_id: UUID, document_id: UUID):
        async with self.db.transaction() as conn:
            await conn.execute(
                """DELETE FROM jobs WHERE kind = 'index_document' AND target_id = %s
                   AND EXISTS (SELECT 1 FROM documents WHERE id = %s AND knowledge_id = %s)""",
                (document_id, document_id, knowledge_id),
            )
            return (await conn.execute(
                "DELETE FROM documents WHERE id = %s AND knowledge_id = %s", (document_id, knowledge_id),
            )).rowcount

    async def retry(self, knowledge_id: UUID, document_id: UUID):
        async with self.db.transaction() as conn:
            failed = await (await conn.execute(
                """SELECT j.target_id FROM jobs j JOIN documents d ON d.id = j.target_id
                   WHERE j.kind = 'index_document' AND j.state = 'failed' AND d.knowledge_id = %s
                     AND d.id = %s AND d.contents IS NOT NULL FOR UPDATE OF j""", (knowledge_id, document_id),
            )).fetchone()
            if failed:
                await enqueue(conn, "index_document", document_id)
            return failed is not None

    async def read_file(self, document_id: UUID):
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                """SELECT filename, contents FROM documents
                   WHERE id = %s AND contents IS NOT NULL""", (document_id,),
            )).fetchone()

    async def finish_index(self, job, chunks, model: str):
        async with self.db.transaction() as conn:
            if not await finish(conn, job):
                return
            document_id = job["target_id"]
            async with conn.cursor() as cursor:
                await cursor.executemany(
                    """INSERT INTO document_chunks (document_id, position, page, text, embedding, embedding_model)
                       VALUES (%s, %s, %s, %s, %s::vector, %s)""",
                    [(document_id, pos, page, text, json.dumps(values), model)
                     for pos, (page, text, values) in enumerate(chunks)],
                )
            await conn.execute("UPDATE documents SET contents = NULL WHERE id = %s", (document_id,))

    async def search(self, knowledge_id: UUID, vector: list[float], model: str):
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                """SELECT * FROM (
                     SELECT d.filename, c.page, c.text, 1 - (c.embedding <=> %s::vector) AS similarity
                     FROM document_chunks c JOIN documents d ON d.id = c.document_id
                     WHERE d.knowledge_id = %s AND c.embedding_model = %s ORDER BY similarity DESC LIMIT 5
                   ) top WHERE similarity >= 0.30""", (json.dumps(vector), knowledge_id, model),
            )).fetchall()
