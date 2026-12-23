import asyncio
import json
import os
from datetime import datetime, timezone
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from openmeet_api.core.db import Postgres
from openmeet_api.features.knowledge.store import KnowledgeStore
from openmeet_api.features.meetings.session import TransportProbe
from openmeet_api.features.meetings.store import MeetingStore
from openmeet_api.jobs.queue import claim
from openmeet_api.transports.base import MeetingEvent, Platform, Status, StatusChange, Utterance
from openmeet_api.worker import process


@pytest.fixture
def db():
    dsn = os.getenv("OPENMEET_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set OPENMEET_TEST_DATABASE_URL to a PostgreSQL test database with pgvector")
    schema = f"openmeet_test_{uuid4().hex}"
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            yield Postgres(make_conninfo(dsn, options=f"-csearch_path={schema},public"))
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_postgres_archive_restart_and_vector_worker(db, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENMEET_ADMIN_TOKEN", "fixture-only-operator-token-123456789")
    monkeypatch.setenv("OPENMEET_PUBLIC_URL", "https://openmeet.example")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-only-key")
    monkeypatch.setenv("OPENMEET_CREDENTIALS_FILE", str(tmp_path / "credentials.bin"))

    class Provider:
        async def join(self, spec):
            return uuid4()

    summary = {"overview": "Release plans agreed.", "decisions": ["Ship Friday."], "action_items": []}
    vector = [1.0] + [0.0] * 1535

    def model(request):
        if request.url.path.endswith("/embeddings"):
            payload = json.loads(request.content)
            return httpx.Response(200, json={"data": [
                {"index": index, "embedding": vector} for index, _ in enumerate(payload["input"])
            ]})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(summary)}}]})

    async def run():
        await db.migrate()
        await db.migrate()
        store = MeetingStore(db)
        knowledge = KnowledgeStore(db)
        base = await knowledge.create_base("Release notes", allow_spoken_answers=True)
        document = await knowledge.upload(base["id"], "release.md", b"Ship Friday.")
        assert document
        async with httpx.AsyncClient(transport=httpx.MockTransport(model)) as client:
            job = await claim(db, "index_document")
            assert job["kind"] == "index_document"
            await process(db, client, job)
            assert await knowledge.ready(base["id"])
            results = await knowledge.search(base["id"], vector, "text-embedding-3-small")
            assert await knowledge.search(base["id"], vector, "gemini-embedding-2") == []
            assert results[0]["text"] == "Ship Friday."

            probe = TransportProbe(Provider(), "https://openmeet.example", store)
            meeting = await probe.start(uuid4(), "https://zoom.us/j/12345678901", Platform.ZOOM, "OpenMeet", base["id"])
            recovered = TransportProbe(Provider(), "https://openmeet.example", store)
            await recovered.restore()
            assert (await recovered.get(meeting.id)).authenticates(meeting.agent_token)
            turn = MeetingEvent("turn-1", meeting.bot_id, meeting.id, Utterance(1, "Sam", "Ship Friday.", 2, 3))
            assert await recovered.receive(turn)
            assert await recovered.receive(turn) is None
            # An unanswered greeting makes way for the question that follows it.
            for delivery, text, at in (("greet", "hello open mate", 5), ("ask", "what did we decide", 8)):
                assert await recovered.receive(MeetingEvent(
                    delivery, meeting.bot_id, meeting.id, Utterance(1, "Sam", text, at, None)))
            async with db.transaction() as conn:
                rows = await (await conn.execute("SELECT delivery_id, state FROM meeting_questions")).fetchall()
            assert {row["delivery_id"]: row["state"] for row in rows} == {"greet": "interrupted", "ask": "pending"}
            assert await knowledge.delete_base(base["id"]) is None
            ended = MeetingEvent(
                "call-ended", meeting.bot_id, meeting.id, StatusChange(Status.ENDED, datetime.now(timezone.utc), None),
            )
            assert await recovered.receive(ended)
            async with db.transaction() as conn:
                await conn.execute("UPDATE jobs SET available_at = now() WHERE kind = 'summary'")
            job = await claim(db, "summary")
            assert job["kind"] == "summary"
            await process(db, client, job)
            assert (await store.archive(meeting.id))["summary"] == summary
            assert len(await store.transcript(meeting.id)) == 3
            assert await knowledge.delete_document(base["id"], document["id"])
            assert await knowledge.search(base["id"], vector, "text-embedding-3-small") == []
            assert await store.delete(meeting.id)
            assert await store.archive(meeting.id) is None

    asyncio.run(run())
