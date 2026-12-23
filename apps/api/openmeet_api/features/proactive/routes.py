from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from openmeet_api import contracts
from openmeet_api.core.ai import explain
from openmeet_api.core.credentials import ProviderKeys
from openmeet_api.features.meetings.routes import admin, get_session, security
from openmeet_api.features.meetings.session import TransportProbe
from openmeet_api.transports.base import Utterance


router = APIRouter(prefix="/transport")
Operator = Annotated[TransportProbe, Depends(admin)]


class Level(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: Literal["off", "private", "ask"]


async def _status(state) -> dict:
    counts = {"notes": 0, "shared": 0, "dismissed": 0, "offers": 0}
    if state.db:
        async with state.db.transaction() as conn:
            counts = await (await conn.execute(
                """SELECT count(*) FILTER (WHERE kind = 'note') AS notes,
                          count(*) FILTER (WHERE kind = 'note' AND status IN ('spoken', 'shown')) AS shared,
                          count(*) FILTER (WHERE kind = 'note' AND status = 'rejected') AS dismissed,
                          count(*) FILTER (WHERE kind = 'offer' AND status IN ('spoken', 'shown')) AS offers
                   FROM turns""")).fetchone()
    return {"level": state.credentials.saved.proactive, **counts}


@router.get("/proactive")
async def proactive(request: Request, response: Response, _: Operator) -> contracts.Proactive:
    response.headers.update(security)
    return await _status(request.app.state)


@router.put("/proactive")
async def set_proactive(body: Level, request: Request, response: Response, probe: Operator) -> contracts.Proactive:
    """Unlike the keys, this can change during a meeting."""
    response.headers.update(security)
    state = request.app.state
    try:
        state.credentials.save(ProviderKeys(proactive=body.level))
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    except OSError:
        raise HTTPException(503, "OpenMeet could not save to its data directory") from None
    if body.level != "ask" and probe.active:
        state.floor.withdraw_offers(probe.active)
    return await _status(state)


@router.post("/sessions/{session_id}/proactive/replay")
async def replay(session_id: UUID, request: Request, response: Response, probe: Operator) -> contracts.ProactiveReplay:
    """Try it on a finished meeting. Nothing is saved or said."""
    response.headers.update(security)
    state, session = request.app.state, await get_session(probe, session_id)
    if not session.status.terminal:
        raise HTTPException(409, "Wait until the meeting has ended")
    if state.credentials.ai is None:
        raise HTTPException(409, "Set up an AI provider first")
    captions = [Utterance(**row) for row in await probe.store.transcript(session_id)] if probe.store else sorted(
        session.utterances, key=lambda item: item.start_seconds)
    try:
        notes, complete = await state.watcher.replay(captions, session.knowledge_id)
    except Exception as error:
        raise HTTPException(502, explain(error)) from None
    return {"notes": notes, "complete": complete}
