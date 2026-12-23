from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, StringConstraints

from openmeet_api import contracts
from openmeet_api.features.meetings.routes import admin, bearer, get_session, security, snapshot
from openmeet_api.features.meetings.session import TransportProbe
from openmeet_api.gateway import events
from openmeet_api.gateway.agents import Profile
from openmeet_api.gateway.gateway import Gateway
from openmeet_api.gateway.policy import Refused, Risk, Visibility


router = APIRouter()
Operator = Annotated[TransportProbe, Depends(admin)]


def gateway(request: Request) -> Gateway:
    if request.app.state.gateway.store is None:
        raise HTTPException(503, "Enable PostgreSQL to connect agents")
    return request.app.state.gateway


Agents = Annotated[Gateway, Depends(gateway)]


class AgentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # People call agents by name, and the name is read aloud, so keep it to plain words.
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40, pattern=r"^\w[\w -]*$")]
    owner: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40, pattern=r"^[\w .'-]*$")] = ""
    risk: Risk = "draft_write"
    visibility: Visibility = "call_shareable"
    takes_tasks: bool = True


def found[T](value: T | None) -> T:
    if value is None:
        raise HTTPException(404, "Unknown agent")
    return value


@router.get("/transport/agents")
async def list_agents(_: Operator, agents: Agents, response: Response) -> list[contracts.Agent]:
    response.headers.update(security)
    return await agents.store.list()


@router.post("/transport/agents", status_code=201)
async def add_agent(body: AgentInput, _: Operator, agents: Agents, response: Response) -> contracts.AgentWithToken:
    response.headers.update(security)
    try:
        agent, token = await agents.store.create(**body.model_dump())
    except Refused as error:
        raise HTTPException(409, str(error)) from None
    return {"agent": agent, "token": token}


@router.put("/transport/agents/{agent_id}")
async def change_agent(
    agent_id: UUID, body: AgentInput, _: Operator, agents: Agents, response: Response,
) -> contracts.Agent:
    response.headers.update(security)
    try:
        agent = found(await agents.store.update(agent_id, **body.model_dump()))
    except Refused as error:
        raise HTTPException(409, str(error)) from None
    agents.refresh(Profile.of(agent))
    return agent


@router.post("/transport/agents/{agent_id}/token")
async def replace_token(agent_id: UUID, _: Operator, agents: Agents, response: Response) -> contracts.AgentWithToken:
    """The old token stops working at once."""
    response.headers.update(security)
    agent, token = await agents.store.replace_token(agent_id)
    return {"agent": found(agent), "token": token}


@router.delete("/transport/agents/{agent_id}")
async def remove_agent(agent_id: UUID, _: Operator, agents: Agents, response: Response) -> contracts.Deleted:
    response.headers.update(security)
    if not await agents.store.delete(agent_id):
        raise HTTPException(404, "Unknown agent")
    if agents.live:
        await agents.detach(agents.live, str(agent_id))
    return {"deleted": True}


@router.put("/transport/sessions/{session_id}/agents/{agent_id}")
async def bring_agent(
    session_id: UUID, agent_id: UUID, probe: Operator, agents: Agents, response: Response,
) -> contracts.Session:
    response.headers.update(security)
    session = await get_session(probe, session_id)
    try:
        await agents.attach(session, found(await agents.store.get(agent_id)))
    except Refused as error:
        raise HTTPException(409, str(error)) from None
    return snapshot(session)


@router.delete("/transport/sessions/{session_id}/agents/{agent_id}")
async def send_agent_away(
    session_id: UUID, agent_id: UUID, probe: Operator, agents: Agents, response: Response,
) -> contracts.Session:
    response.headers.update(security)
    session = await get_session(probe, session_id)
    await agents.detach(session, str(agent_id))
    return snapshot(session)


async def _decide(request: Request, probe: TransportProbe, session_id: UUID, turn_id: UUID):
    session = await get_session(probe, session_id)
    request.app.state.floor.update(session)  # Expires anything that is too old to approve.
    turn = next((item for item in session.turns if item.id == turn_id), None)
    if turn is None or turn.status != "awaiting_approval":
        raise HTTPException(409, "That request is no longer waiting")
    return session, turn


@router.post("/transport/sessions/{session_id}/turns/{turn_id}/approve")
async def approve_turn(
    session_id: UUID, turn_id: UUID, request: Request, probe: Operator, response: Response,
) -> contracts.Session:
    response.headers.update(security)
    session, turn = await _decide(request, probe, session_id, turn_id)
    request.app.state.floor.release(session, turn)
    return snapshot(session)


@router.post("/transport/sessions/{session_id}/turns/{turn_id}/reject")
async def reject_turn(
    session_id: UUID, turn_id: UUID, request: Request, probe: Operator, response: Response,
) -> contracts.Session:
    response.headers.update(security)
    session, turn = await _decide(request, probe, session_id, turn_id)
    request.app.state.floor.set_turn(session, turn, "rejected")
    return snapshot(session)


@router.get("/transport/events", response_class=StreamingResponse)
async def operator_events(
    request: Request, probe: Operator, credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
) -> StreamingResponse:
    async def allowed() -> bool:
        try:
            return bool(admin(request, credentials))
        except HTTPException:
            return False  # Signed out since the stream started.

    return events.respond(request, probe.bus, lambda event: True, allowed)


@router.get("/gateway/events", response_class=StreamingResponse)
async def agent_events(
    request: Request, agents: Agents, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> StreamingResponse:
    """Live events from the agent's own meetings. Send Last-Event-ID to pick up where the last connection ended."""
    token = credentials.credentials if credentials else ""
    agent = await agents.store.authenticate(token)
    if agent is None or agents.state.probe is None:
        raise HTTPException(401, "Invalid agent token", headers={"WWW-Authenticate": "Bearer"})

    agents.touch(agent)

    async def allowed() -> bool:
        return await agents.store.authenticate(token) is not None and agents.touch(agent)

    return events.respond(request, agents.state.probe.bus, lambda event: agents.sees(agent, event), allowed)
