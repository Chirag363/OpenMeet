import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from langsmith import tracing_context
from psycopg import Error as DatabaseError

from openmeet_api.core.config import TransportSettings
from openmeet_api.core.credentials import CredentialStore
from openmeet_api.core.db import Postgres
from openmeet_api.features.agent.answer import AnswerInput, openai_answer_graph
from openmeet_api.features.agent.speech import synthesize
from openmeet_api.features.knowledge.embeddings import embed
from openmeet_api.features.knowledge.routes import router as knowledge_router
from openmeet_api.features.knowledge.store import KnowledgeStore
from openmeet_api.features.meetings.replies import LiveReplies
from openmeet_api.features.meetings.routes import router
from openmeet_api.features.meetings.session import TransportProbe
from openmeet_api.features.meetings.store import MeetingStore
from openmeet_api.transports.base import MeetingTransport, Status, TransportError
from openmeet_api.transports.recall.client import RecallTransport


logger = logging.getLogger(__name__)


async def reconcile_meetings(probe, replies, keys):
    delay = 5
    while True:
        await asyncio.sleep(delay)
        session = next((item for item in probe.sessions.values() if not item.status.terminal), None)
        if session is None or session.status not in (Status.JOIN_UNCONFIRMED, Status.STOPPING):
            if session is not None and session.status == Status.LISTENING:
                replies.update(session, keys.openai_key)
            delay = 5
            continue
        try:
            updated = await probe.recover(session)
            if updated:
                replies.update(updated, keys.openai_key)
        except (TransportError, DatabaseError) as error:
            logger.warning("Meeting reconciliation failed (%s)", type(error).__name__)
        delay = min(delay * 2, 60) if session.status in (Status.JOIN_UNCONFIRMED, Status.STOPPING) else 5


def create_app(
    settings: TransportSettings | None = None, transport: MeetingTransport | None = None,
    *, credential_path: Path | None = None, replies: LiveReplies | None = None,
    database: Postgres | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings_for_app = settings if settings is not None else TransportSettings.from_env()
        app.state.settings = settings_for_app
        app.state.probe = None
        app.state.credentials = None
        db = database or Postgres.from_env()
        if db:
            await db.migrate()
        app.state.db = db
        meeting_store = MeetingStore(db) if db else None
        knowledge = KnowledgeStore(db) if db and db.knowledge_enabled else None
        app.state.knowledge = knowledge
        async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5), trust_env=False) as client:
            if settings_for_app is not None:
                keys = CredentialStore(settings_for_app, credential_path or Path(
                    os.getenv("OPENMEET_CREDENTIALS_FILE", "../../.openmeet/provider-keys.bin")
                ))
                app.state.credentials = keys
                app.state.http = client
                provider = transport or RecallTransport(
                    client, region=keys.recall_region, api_key=keys.recall_api_key,
                )
                app.state.probe = TransportProbe(provider, settings_for_app.public_url, meeting_store)
                await app.state.probe.restore()
            app.state.transport_override = transport
            app.state.chat_model = os.getenv("OPENMEET_CHAT_MODEL") or "gpt-5.4-mini"
            app.state.speech_model = os.getenv("OPENMEET_SPEECH_MODEL") or "gpt-realtime-2.1-mini"

            async def answer(key: str, evidence: AnswerInput) -> str:
                graph = openai_answer_graph(client, key, app.state.chat_model)
                with tracing_context(enabled=False):
                    return (await graph.ainvoke(evidence))["answer"]

            async def speak(key: str, text: str) -> bytes:
                return await synthesize(key, app.state.speech_model, text)

            async def retrieve(key, knowledge_id, question):
                if not await knowledge.ready(knowledge_id, for_speech=True):
                    return []
                vector, = await embed(client, key, [question[:2000]])
                return await knowledge.search(knowledge_id, vector)

            app.state.replies = replies or LiveReplies(
                answer, speak,
                retrieve=retrieve if knowledge else None,
                save_answer=meeting_store.save_answer if meeting_store else None,
                finish_question=meeting_store.finish_question if meeting_store else None,
            )
            reconciliation = None
            if app.state.probe is not None:
                for session in app.state.probe.sessions.values():
                    app.state.replies.update(session, keys.openai_key)
                reconciliation = asyncio.create_task(reconcile_meetings(app.state.probe, app.state.replies, keys))
            try:
                yield
            finally:
                if reconciliation is not None:
                    reconciliation.cancel()
                    await asyncio.gather(reconciliation, return_exceptions=True)
                await app.state.replies.shutdown()

    app = FastAPI(title="OpenMeet", lifespan=lifespan, redirect_slashes=False)
    app.include_router(router)
    app.include_router(knowledge_router)

    @app.exception_handler(DatabaseError)
    async def database_error(request: Request, error: DatabaseError):
        return JSONResponse({"detail": "The OpenMeet database is unavailable. Retry shortly."}, status_code=503)

    @app.get("/health")
    async def health(request: Request) -> dict[str, str]:
        db = request.app.state.db
        if db:
            async with db.transaction() as conn:
                await conn.execute("SELECT 1")
        return {"status": "ok"}

    return app


app = create_app()
