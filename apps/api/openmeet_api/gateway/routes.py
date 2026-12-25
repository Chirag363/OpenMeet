import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, StringConstraints

from openmeet_api import contracts
from openmeet_api.core.ai import explain
from openmeet_api.features.agent.assistant import Assistant
from openmeet_api.features.meetings.routes import admin, bearer, get_session, security, set_sharing, snapshot
from openmeet_api.features.meetings.session import TransportProbe
from openmeet_api.gateway import events
from openmeet_api.gateway.agents import Profile
from openmeet_api.gateway.gateway import Gateway
from openmeet_api.gateway.policy import Refused, Risk, Visibility
from openmeet_api.harness import Handover, Question, without_citations
from openmeet_api.transports.base import Status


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
    if turn is None or turn.status not in ("awaiting_approval", "noted"):
        raise HTTPException(409, "That request is no longer waiting")
    return session, turn


@router.post("/transport/sessions/{session_id}/turns/{turn_id}/approve")
async def approve_turn(
    session_id: UUID, turn_id: UUID, request: Request, probe: Operator, response: Response,
) -> contracts.Session:
    response.headers.update(security)
    session, turn = await _decide(request, probe, session_id, turn_id)
    if session.status != Status.LISTENING:
        raise HTTPException(409, "The bot is not listening in the call")
    if turn.kind == "work":
        if not session.sharing:
            await set_sharing(request.app.state, session, True)
        # Sharing takes a moment. The agent may have taken it back, or someone else may have decided.
        if turn.status != "awaiting_approval":
            raise HTTPException(409, "That request is no longer waiting")
        request.app.state.floor.show_work(session, turn)
    else:
        request.app.state.floor.release(session, turn)
    return snapshot(session)


@router.post("/transport/sessions/{session_id}/turns/{turn_id}/reject")
async def reject_turn(
    session_id: UUID, turn_id: UUID, request: Request, probe: Operator, response: Response,
) -> contracts.Session:
    response.headers.update(security)
    session, turn = await _decide(request, probe, session_id, turn_id)
    floor = request.app.state.floor
    if turn.kind == "note":
        floor.withdraw_offers(session)
    floor.set_turn(session, turn, "rejected")
    return snapshot(session)


@router.delete("/transport/sessions/{session_id}/work")
async def take_down_work(
    session_id: UUID, request: Request, probe: Operator, response: Response,
) -> contracts.Session:
    """Clear finished work from the shared screen. The screen itself stays shared."""
    response.headers.update(security)
    session = await get_session(probe, session_id)
    request.app.state.floor.take_down(session)
    return snapshot(session)


class HandoverInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: Annotated[str, StringConstraints(max_length=40)]
    person: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40, pattern=r"^\w[\w .'-]*$")]
    brief: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    approve: bool = True


@router.put("/transport/sessions/{session_id}/handover")
async def hand_over(
    session_id: UUID, body: HandoverInput, request: Request, probe: Operator, response: Response,
) -> contracts.Session:
    """Step out, and let an agent answer questions put to you."""
    response.headers.update(security)
    session = await get_session(probe, session_id)
    if session.status != Status.LISTENING:
        raise HTTPException(409, "Wait until the bot is listening in the call")
    helper = session.agents.get(body.agent_id)
    if body.agent_id != "openmeet" and not (helper and helper.available()):
        raise HTTPException(409, "Choose an agent that is in this call and may speak")
    await request.app.state.floor.hand_over(session, Handover(**body.model_dump()))
    return snapshot(session)


@router.delete("/transport/sessions/{session_id}/handover")
async def take_back(
    session_id: UUID, request: Request, probe: Operator, response: Response,
) -> contracts.Session:
    response.headers.update(security)
    session = await get_session(probe, session_id)
    await request.app.state.floor.hand_over(session, None)
    return snapshot(session)


class MessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: Annotated[str, StringConstraints(max_length=40)] = "openmeet"
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


@router.get("/transport/sessions/{session_id}/messages")
async def read_messages(
    session_id: UUID, probe: Operator, agents: Agents, response: Response,
) -> list[contracts.Message]:
    response.headers.update(security)
    await get_session(probe, session_id)
    return await agents.messages.all(session_id)


@router.post("/transport/sessions/{session_id}/messages")
async def send_message(
    session_id: UUID, body: MessageInput, request: Request, probe: Operator, agents: Agents, response: Response,
) -> list[contracts.Message]:
    """Write to an agent in the meeting privately. OpenMeet itself replies at once, also after the meeting."""
    response.headers.update(security)
    session, state = await get_session(probe, session_id), request.app.state
    if body.agent_id == "openmeet":
        if state.credentials.ai is None:
            raise HTTPException(409, "Set up an AI provider first")
        earlier = [item["text"] for item in await agents.messages.all(session_id, "openmeet") if not item["from_operator"]]
        try:
            async with asyncio.timeout(34):
                reply = await Assistant(
                    state.http, state.credentials, state.connectors, state.knowledge, state.actions, state.tasks,
                ).answer(Question(
                    "private", body.text, tuple(sorted(session.utterances, key=lambda item: item.start_seconds)),
                    earlier[-1] if earlier else None, session.knowledge_id, session.id), in_meeting=False)
        except Exception as failure:
            raise HTTPException(502, explain(failure.__cause__ or failure)) from None
        await agents.message(session, "openmeet", "OpenMeet", body.text, from_operator=True)
        await agents.message(session, "openmeet", "OpenMeet", without_citations(reply.text), from_operator=False)
    else:
        remote = session.agents.get(body.agent_id)
        if remote is None or session.status.terminal:
            raise HTTPException(409, "That agent is not in this call")
        await agents.message(session, remote.id, remote.name, body.text, from_operator=True)
        remote.inbox.append(body.text)
    return await agents.messages.all(session_id)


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
