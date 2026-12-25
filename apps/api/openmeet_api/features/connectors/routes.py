import asyncio
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, StringConstraints

from openmeet_api import contracts
from openmeet_api.core.ai import explain
from openmeet_api.features.agent.assistant import Assistant
from openmeet_api.features.connectors.tools import APPS, Connectors
from openmeet_api.features.meetings.routes import admin, security
from openmeet_api.harness import Question


router = APIRouter(prefix="/transport/connectors", dependencies=[Depends(admin)])


class Ask(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Link(BaseModel):
    callback_url: Annotated[str, StringConstraints(max_length=300, pattern=r"^https?://")]


def connectors(request: Request) -> Connectors:
    return request.app.state.connectors


Service = Annotated[Connectors, Depends(connectors)]


@router.get("")
async def status(response: Response, service: Service) -> contracts.ConnectorStatus:
    response.headers.update(security)
    saved, linked, error = service.keys.saved, {}, None
    if saved.composio_key:
        try:
            linked = await service.connected()
        except (httpx.HTTPError, KeyError, ValueError) as failure:
            error = explain(failure)
    return {
        "treg": {"configured": bool(saved.treg_key), "in_meetings": saved.treg_in_meetings},
        "composio": {
            "configured": bool(saved.composio_key), "in_meetings": saved.composio_in_meetings,
            "everyone": saved.composio_everyone, "error": error,
            "places": {"linear": saved.linear_team, "jira": saved.jira_project, "github": saved.github_repo,
                       "slack": saved.slack_channel},
            "jira_issue_type": saved.jira_issue_type,
            "apps": [{"id": app, "label": label, "enabled": app in service.apps, "connected": linked.get(app, False)}
                     for app, label in APPS.items()],
        },
    }


@router.post("/link/{app}")
async def link(app: str, body: Link, response: Response, service: Service) -> contracts.ConnectorLink:
    response.headers.update(security)
    if app not in service.apps or not service.keys.saved.composio_key:
        raise HTTPException(409, "Turn this app on and save before connecting an account")
    try:
        return {"url": await service.link(app, body.callback_url)}
    except (httpx.HTTPError, KeyError) as failure:
        raise HTTPException(502, f"Composio could not start the connection. {explain(failure)}") from None


@router.post("/ask")
async def ask(body: Ask, request: Request, response: Response, service: Service) -> contracts.PrivateAnswer:
    """Try the connected tools privately, without a meeting."""
    response.headers.update(security)
    if service.keys.ai is None:
        raise HTTPException(409, "Set up an AI provider first")
    try:
        async with asyncio.timeout(34):
            reply = await Assistant(
                request.app.state.http, service.keys, service, actions=request.app.state.actions,
                outcomes=request.app.state.outcomes).answer(
                Question("private", body.question), in_meeting=False)
    except Exception as failure:
        raise HTTPException(502, explain(failure)) from None
    return {"answer": reply.text, "used": [source.filename for source in reply.sources]}
