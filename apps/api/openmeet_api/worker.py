import asyncio
import logging
import os
import time
from pathlib import Path

import httpx
from psycopg import Error as DatabaseError
from psycopg.types.json import Jsonb

from openmeet_api.core.config import TransportSettings
from openmeet_api.core.credentials import CredentialStore
from openmeet_api.core.db import Postgres
from openmeet_api.features.knowledge.content import DocumentError, extract_chunks
from openmeet_api.features.knowledge.embeddings import embed
from openmeet_api.features.knowledge.pdf import extract_pdf_chunks
from openmeet_api.features.knowledge.store import KnowledgeStore
from openmeet_api.features.meetings.store import MeetingStore
from openmeet_api.features.meetings.summary import SummaryBudgetError, summarize
from openmeet_api.features.outcomes.compare import connect
from openmeet_api.features.outcomes.store import OutcomeStore
from openmeet_api.jobs.queue import claim, finish, hold


logger = logging.getLogger("openmeet.worker")
KINDS = ("summary", "index_document")
MAX_SECONDS = 1800
PERMANENT_PROVIDER_STATUSES = {400, 401, 403, 404, 413, 422}


async def process(db, client, job):
    path = Path(os.getenv("OPENMEET_CREDENTIALS_FILE", "../../.openmeet/provider-keys.bin"))
    try:
        settings = TransportSettings.from_env()
        keys = CredentialStore(settings, path) if settings else None
        ai = keys.ai if keys else None
        endpoint = (ai.chat if ai else None) if job["kind"] == "summary" else (keys.embedding if keys else None)
    except (OSError, ValueError):
        async with db.transaction() as conn:
            await finish(conn, job, "OpenMeet could not read its provider settings.", retryable=False)
        return
    if endpoint is None:
        async with db.transaction() as conn:
            await finish(conn, job, "Set up an AI provider in Settings and retry.", retryable=False)
        return

    try:
        async with asyncio.timeout(MAX_SECONDS):
            if job["kind"] == "summary":
                records = await MeetingStore(db).transcript(job["target_id"])
                if not records:
                    async with db.transaction() as conn:
                        await finish(conn, job, "No transcript is available.", retryable=False)
                    return
                notes = await summarize(client, endpoint, records)
                found = await connect(client, endpoint, OutcomeStore(db), job["target_id"], notes.items, records)
                async with db.transaction() as conn:
                    await conn.execute("SELECT id FROM meetings WHERE id = %s FOR UPDATE", (job["target_id"],))
                    if await finish(conn, job):
                        await conn.execute("UPDATE meetings SET summary = %s WHERE id = %s",
                                           (Jsonb(notes.summary().model_dump()), job["target_id"]))
                        await OutcomeStore.save(conn, job["target_id"], *found)
            elif db.knowledge_enabled:
                store = KnowledgeStore(db)
                document = await store.read_file(job["target_id"])
                if document is None:
                    async with db.transaction() as conn:
                        await finish(conn, job, "Document is unavailable.", retryable=False)
                    return
                filename, contents = document["filename"], document["contents"]
                if Path(filename).suffix.lower() == ".pdf":
                    pieces = await extract_pdf_chunks(contents)
                else:
                    pieces = await asyncio.to_thread(extract_chunks, filename, contents)
                indexed = []
                for offset in range(0, len(pieces), 32):
                    batch = pieces[offset:offset + 32]
                    vectors = await embed(client, endpoint, [text for _, text in batch])
                    indexed.extend((page, text, vector) for (page, text), vector in zip(batch, vectors, strict=True))
                await store.finish_index(job, indexed, endpoint.model)
            else:
                async with db.transaction() as conn:
                    await finish(conn, job, "Document indexing is disabled.", retryable=False)
    except (DocumentError, SummaryBudgetError) as error:
        async with db.transaction() as conn:
            await finish(conn, job, str(error), retryable=False)
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        retryable = status not in PERMANENT_PROVIDER_STATUSES
        logger.warning("kind=%s provider_status=%d retryable=%s", job["kind"], status, retryable)
        message = ("The model provider is temporarily unavailable. Check provider access and retry." if retryable else
                   "The model provider rejected the request. Check the API key and model settings before retrying.")
        async with db.transaction() as conn:
            await finish(conn, job, message, retryable=retryable)
    except (httpx.HTTPError, TimeoutError, OSError, ValueError, KeyError, TypeError, DatabaseError, IndexError) as error:
        logger.warning("%s job error (%s)", job["kind"], type(error).__name__)
        async with db.transaction() as conn:
            await finish(conn, job, "Processing failed. Check provider access and retry.")


async def consume(db: Postgres, client: httpx.AsyncClient, kind: str) -> None:
    while True:
        try:
            job = await claim(db, kind)
            if job is None:
                await asyncio.sleep(1)
                continue
            start = time.monotonic()
            holding = asyncio.create_task(hold(db, job))
            try:
                await process(db, client, job)
            finally:
                holding.cancel()
                logger.info("kind=%s attempt=%d queue_seconds=%.2f processing_seconds=%.2f",
                            kind, job["attempts"], job["queue_seconds"], time.monotonic() - start)
        except Exception as error:  # One bad job must not stop the ones after it.
            logger.warning("Worker interrupted (kind=%s, error=%s)", kind, type(error).__name__)
            await asyncio.sleep(3)


async def run():
    db = Postgres.from_env()
    if db is None:
        raise SystemExit("Set OPENMEET_DATABASE_URL to run the worker")
    await db.migrate()
    async with httpx.AsyncClient(timeout=30, trust_env=False) as client, asyncio.TaskGroup() as consumers:
        for kind in KINDS:
            consumers.create_task(consume(db, client, kind))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run())
