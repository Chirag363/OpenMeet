import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from langsmith import tracing_context
from psycopg import Error as DatabaseError

from openmeet_api.core.ai import AI
from openmeet_api.core.config import TransportSettings
from openmeet_api.core.credentials import CredentialStore
from openmeet_api.core.db import Postgres
from openmeet_api.features.agent.answer import AnswerInput, answer_graph
from openmeet_api.features.agent.speech import synthesize
from openmeet_api.features.connectors.routes import router as connectors_router
from openmeet_api.features.connectors.tools import Connectors, Toolbox
from openmeet_api.features.knowledge.embeddings import embed
from openmeet_api.features.knowledge.routes import router as knowledge_router
from openmeet_api.features.knowledge.store import KnowledgeStore
from openmeet_api.features.meetings.replies import LiveReplies
from openmeet_api.features.meetings.routes import router
from openmeet_api.features.meetings.screens import router as screens_router
from openmeet_api.features.meetings.session import TransportProbe
from openmeet_api.features.meetings.store import MeetingStore
from openmeet_api.transports.base import MeetingTransport, Status, TransportError
from openmeet_api.transports.recall.client import RecallTransport


logger = logging.getLogger(__name__)
logging.getLogger("openmeet").setLevel(logging.INFO)
if not logging.getLogger("openmeet").handlers:
    logging.getLogger("openmeet").addHandler(logging.StreamHandler())


async def reconcile_meetings(probe, replies, keys):
    """Ask the provider for the bot's status, so a missed or unconfigured lifecycle webhook cannot strand a call."""
    delay = 5
    checked = 0.0
    while True:
        await asyncio.sleep(delay)
        delay = 5
        session = next((item for item in probe.sessions.values() if not item.status.terminal), None)
        if session is None or session.status == Status.STARTING:
            continue
        listening = session.status == Status.LISTENING
        if listening:
            replies.update(session, keys.ai)
            if time.monotonic() - checked < 30:
                continue
        checked = time.monotonic()
        try:
            updated = await probe.recover(session)
            if updated:
                replies.update(updated, keys.ai)
        except (TransportError, DatabaseError) as error:
            logger.warning("Meeting reconciliation failed (%s)", type(error).__name__)
            delay = 5 if listening else 15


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
                app.state.connectors = Connectors(client, keys)
                provider = transport or RecallTransport(
                    client, region=keys.recall_region, api_key=keys.recall_api_key,
                )
                app.state.probe = TransportProbe(provider, settings_for_app.public_url, meeting_store)
                app.state.probe.aliases = lambda: keys.wake_names
                await app.state.probe.restore()
            app.state.transport_override = transport

            async def answer(ai: AI, evidence: AnswerInput) -> str:
                toolbox = Toolbox(app.state.connectors, in_meeting=True)
                graph = answer_graph(client, ai.chat, toolbox)
                with tracing_context(enabled=False):
                    async with asyncio.timeout(40):
                        text = (await graph.ainvoke(evidence))["answer"]
                evidence["used"] = toolbox.used
                return text

            async def speak(ai: AI, text: str) -> bytes:
                if ai.speech is None:
                    raise ValueError("No voice provider is configured")
                return await synthesize(client, ai.speech, text)

            async def retrieve(ai: AI, knowledge_id, question):
                if ai.embedding is None or not await knowledge.ready(knowledge_id, for_speech=True):
                    return []
                vector, = await embed(client, ai.embedding, [question[:2000]], query=True)
                return await knowledge.search(knowledge_id, vector, ai.embedding.model)

            app.state.replies = replies or LiveReplies(
                answer, speak,
                retrieve=retrieve if knowledge else None,
                save_answer=meeting_store.save_answer if meeting_store else None,
                finish_question=meeting_store.finish_question if meeting_store else None,
            )
            reconciliation = None
            if app.state.probe is not None:
                for session in app.state.probe.sessions.values():
                    app.state.replies.update(session, keys.ai)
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
    app.include_router(connectors_router)
    app.include_router(screens_router)  # Last: its asset route matches any single name.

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
