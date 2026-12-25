import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg import Error as DatabaseError

from openmeet_api import console, worker
from openmeet_api.core.config import TransportSettings
from openmeet_api.core.credentials import CredentialStore
from openmeet_api.core.db import Postgres
from openmeet_api.features.actions.actions import Actions
from openmeet_api.features.actions.routes import router as actions_router
from openmeet_api.features.actions.store import ActionStore, PeopleStore
from openmeet_api.features.agent.assistant import Assistant
from openmeet_api.features.agent.speech import synthesize
from openmeet_api.features.auth.routes import router as auth_router
from openmeet_api.features.auth.signins import SignIns
from openmeet_api.features.connectors.routes import router as connectors_router
from openmeet_api.features.connectors.servers import ToolServers
from openmeet_api.features.connectors.tools import Connectors
from openmeet_api.features.knowledge.routes import router as knowledge_router
from openmeet_api.features.knowledge.store import KnowledgeStore
from openmeet_api.features.meetings.floor import Floor, Speak, log_event
from openmeet_api.features.meetings.routes import router
from openmeet_api.features.meetings.screens import router as screens_router
from openmeet_api.features.meetings.session import TransportProbe
from openmeet_api.features.meetings.store import MeetingStore
from openmeet_api.features.outcomes.outcomes import Outcomes
from openmeet_api.features.outcomes.routes import router as outcomes_router
from openmeet_api.features.proactive.routes import router as proactive_router
from openmeet_api.features.proactive.watcher import Watcher
from openmeet_api.features.tasks.routes import router as tasks_router, runner as runner_router
from openmeet_api.features.tasks.tasks import Tasks
from openmeet_api.gateway.agents import AgentStore
from openmeet_api.gateway.gateway import Gateway
from openmeet_api.gateway.mcp import route as mcp_route, serve as serve_mcp
from openmeet_api.gateway.routes import router as gateway_router
from openmeet_api.harness import EventBus, MeetingAgent
from openmeet_api.transports.base import MeetingTransport, Status, TransportError
from openmeet_api.transports.recall.client import RecallTransport


logger = logging.getLogger(__name__)
logging.getLogger("openmeet").setLevel(logging.INFO)
if not logging.getLogger("openmeet").handlers:
    logging.getLogger("openmeet").addHandler(logging.StreamHandler())


async def reconcile_meetings(probe, floor, gateway):
    """Ask the provider for the bot's status, so a missed or unconfigured lifecycle webhook cannot strand a call."""
    delay = 5
    checked = 0.0
    while True:
        await asyncio.sleep(delay)
        delay = 5
        session = probe.active
        if session is None or session.status == Status.STARTING:
            continue
        await gateway.leave_if_empty(session)
        listening = session.status == Status.LISTENING
        if listening:
            floor.update(session)
            if time.monotonic() - checked < 30:
                continue
        checked = time.monotonic()
        try:
            updated = await probe.recover(session)
            if updated:
                floor.update(updated)
        except (TransportError, DatabaseError) as error:
            logger.warning("Meeting reconciliation failed (%s)", type(error).__name__)
            delay = 5 if listening else 15


def create_app(
    settings: TransportSettings | None = None, transport: MeetingTransport | None = None,
    *, credential_path: Path | None = None, agent: MeetingAgent | None = None,
    speak: Speak | None = None, database: Postgres | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings_for_app = settings if settings is not None else TransportSettings.from_env()
        app.state.settings = settings_for_app
        app.state.probe = None
        app.state.credentials = app.state.signins = None
        db = database or Postgres.from_env()
        if db:
            await db.migrate()
        app.state.db = db
        meeting_store = MeetingStore(db) if db else None
        knowledge = KnowledgeStore(db) if db and db.knowledge_enabled else None
        app.state.knowledge = knowledge
        bus = EventBus()
        bus.subscribe(log_event)
        keys = connectors = None
        async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5), trust_env=False) as client:
            if settings_for_app is not None:
                keys = CredentialStore(settings_for_app, credential_path or Path(
                    os.getenv("OPENMEET_CREDENTIALS_FILE", "../../.openmeet/provider-keys.bin")
                ))
                app.state.credentials = keys
                app.state.signins = SignIns(settings_for_app.admin_token, db)
                await app.state.signins.load()
                app.state.http = client
                app.state.connectors = connectors = Connectors(client, keys)
                provider = transport or RecallTransport(
                    client, region=keys.recall_region, api_key=keys.recall_api_key,
                )
                app.state.probe = TransportProbe(provider, settings_for_app.public_url, meeting_store, bus)
                app.state.probe.aliases = lambda: keys.wake_names
                if meeting_store:
                    await meeting_store.expire_turns()
                await app.state.probe.restore()
            app.state.transport_override = transport

            async def tell(meeting_id, text: str) -> None:
                if (session := app.state.probe.sessions.get(meeting_id)) and session.status == Status.LISTENING:
                    await app.state.floor.say(session, text)

            app.state.actions = app.state.tasks = app.state.outcomes = None
            if db and connectors:
                app.state.tasks = Tasks(app.state, db, tell)
                app.state.outcomes = Outcomes(app.state, db)
                app.state.actions = Actions(
                    ActionStore(db), PeopleStore(db), ToolServers(db, keys), connectors, bus, tell)
                await app.state.actions.store.recover()

            async def speak_aloud(text: str) -> bytes:
                if keys.speech is None:
                    raise ValueError("No voice provider is configured")
                return await synthesize(client, keys.speech, text)

            app.state.floor = Floor(
                agent or Assistant(client, keys, connectors, knowledge, app.state.actions, app.state.tasks,
                                   app.state.outcomes),
                speak or speak_aloud, bus,
                save_answer=meeting_store.save_answer if meeting_store else None,
                finish_question=meeting_store.finish_question if meeting_store else None,
                add_turn=meeting_store.add_turn if meeting_store else None,
                save_turn=meeting_store.save_turn if meeting_store else None,
                save_handover=meeting_store.save_handover if meeting_store else None,
            )
            app.state.watcher = Watcher(app.state)
            bus.subscribe(app.state.watcher.receive)
            app.state.gateway = Gateway(app.state, AgentStore(db) if db else None)
            background = []
            if db and os.getenv("OPENMEET_RUN_WORKER") == "1":
                background = [asyncio.create_task(worker.consume(db, client, kind)) for kind in worker.KINDS]
            if app.state.tasks:
                background.append(asyncio.create_task(app.state.tasks.run()))
                background.append(asyncio.create_task(app.state.outcomes.run()))
            if app.state.probe is not None:
                for session in app.state.probe.sessions.values():
                    app.state.floor.update(session)
                background.append(asyncio.create_task(
                    reconcile_meetings(app.state.probe, app.state.floor, app.state.gateway)))
            try:
                async with serve_mcp(app):
                    yield
            finally:
                for task in background:
                    task.cancel()
                await asyncio.gather(*background, return_exceptions=True)
                if app.state.tasks:
                    await app.state.tasks.shutdown()
                await app.state.watcher.shutdown()
                await app.state.floor.shutdown()

    app = FastAPI(title="OpenMeet", lifespan=lifespan, redirect_slashes=False)
    app.add_middleware(console.Front)
    app.include_router(router)
    app.include_router(auth_router)
    app.include_router(knowledge_router)
    app.include_router(connectors_router)
    app.include_router(actions_router)
    app.include_router(tasks_router)
    app.include_router(runner_router)
    app.include_router(outcomes_router)
    app.include_router(gateway_router)
    app.include_router(proactive_router)
    app.router.routes.append(mcp_route)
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

    if pages := console.pages():
        app.mount("/", pages)  # After every route, because it answers any path.
    return app


app = create_app()
