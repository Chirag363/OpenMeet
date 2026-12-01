import asyncio
import logging
import os
from pathlib import Path

import httpx
from psycopg import Error as DatabaseError
from psycopg.types.json import Jsonb

from .config import TransportSettings
from .db.jobs import claim, finish
from .db.knowledge import KnowledgeStore
from .db.meetings import MeetingStore
from .db.postgres import Postgres
from .knowledge.content import DocumentError, extract_chunks
from .knowledge.embeddings import embed
from .meetings.summary import summarize
from .providers.credentials import CredentialStore


logger = logging.getLogger("openmeet.worker")


async def process(db, client, job):
    path = Path(os.getenv("OPENMEET_CREDENTIALS_FILE", "../.openmeet/provider-keys.bin"))
    try:
        settings = TransportSettings.from_env()
        key = CredentialStore(settings, path).openai_key if settings else ""
    except (OSError, ValueError):
        async with db.transaction() as conn:
            await finish(conn, job, "OpenMeet could not read its provider settings.", retryable=False)
        return
    if not key:
        async with db.transaction() as conn:
            await finish(conn, job, "Set up the OpenAI key and retry.", retryable=False)
        return

    try:
        async with asyncio.timeout(190):
            if job["kind"] == "summary":
                records = await MeetingStore(db).transcript(job["target_id"])
                if not records:
                    async with db.transaction() as conn:
                        await finish(conn, job, "No transcript is available.", retryable=False)
                    return
                model = os.getenv("OPENMEET_CHAT_MODEL") or "gpt-5.4-mini"
                summary = await summarize(client, key, model, records)
                async with db.transaction() as conn:
                    await conn.execute("SELECT id FROM meetings WHERE id = %s FOR UPDATE", (job["target_id"],))
                    if await finish(conn, job):
                        await conn.execute("UPDATE meetings SET summary = %s WHERE id = %s",
                                           (Jsonb(summary.model_dump()), job["target_id"]))
            elif db.knowledge_enabled:
                store = KnowledgeStore(db)
                document = await store.read_file(job["target_id"])
                if document is None:
                    async with db.transaction() as conn:
                        await finish(conn, job, "Document is unavailable.", retryable=False)
                    return
                pieces = await asyncio.to_thread(extract_chunks, document["filename"], document["contents"])
                indexed = []
                for offset in range(0, len(pieces), 32):
                    batch = pieces[offset:offset + 32]
                    vectors = await embed(client, key, [text for _, text in batch])
                    indexed.extend((page, text, vector) for (page, text), vector in zip(batch, vectors, strict=True))
                await store.finish_index(job, indexed)
            else:
                async with db.transaction() as conn:
                    await finish(conn, job, "Document indexing is disabled.", retryable=False)
    except DocumentError as error:
        async with db.transaction() as conn:
            await finish(conn, job, str(error), retryable=False)
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError, DatabaseError, IndexError) as error:
        logger.warning("%s job error (%s)", job["kind"], type(error).__name__)
        async with db.transaction() as conn:
            await finish(conn, job, "Processing failed. Check provider access and retry.")


async def run():
    db = Postgres.from_env()
    if db is None:
        raise SystemExit("Set OPENMEET_DATABASE_URL to run the worker")
    await db.migrate()
    async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
        while True:
            try:
                job = await claim(db)
                if job:
                    await process(db, client, job)
                else:
                    await asyncio.sleep(1)
            except DatabaseError:
                logger.warning("Worker database connection interrupted")
                await asyncio.sleep(3)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run())
