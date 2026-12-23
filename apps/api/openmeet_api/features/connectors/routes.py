import asyncio
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, StringConstraints

from openmeet_api.core.ai import explain
from openmeet_api.features.agent.answer import answer_graph
from openmeet_api.features.connectors.tools import APPS, Connectors, Toolbox
from openmeet_api.features.meetings.routes import admin, security


router = APIRouter(prefix="/transport/connectors", dependencies=[Depends(admin)])


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Link(BaseModel):
    callback_url: Annotated[str, StringConstraints(max_length=300, pattern=r"^https?://")]


def connectors(request: Request) -> Connectors:
    return request.app.state.connectors


Service = Annotated[Connectors, Depends(connectors)]


@router.get("")
async def status(response: Response, service: Service) -> dict:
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
            "configured": bool(saved.composio_key), "in_meetings": saved.composio_in_meetings, "error": error,
            "apps": [{"id": app, "label": label, "enabled": app in service.apps, "connected": linked.get(app, False)}
                     for app, label in APPS.items()],
        },
    }


@router.post("/link/{app}")
async def link(app: str, body: Link, response: Response, service: Service) -> dict:
    response.headers.update(security)
    if app not in service.apps or not service.keys.saved.composio_key:
        raise HTTPException(409, "Turn this app on and save before connecting an account")
    try:
        return {"url": await service.link(app, body.callback_url)}
    except (httpx.HTTPError, KeyError) as failure:
        raise HTTPException(502, f"Composio could not start the connection. {explain(failure)}") from None


@router.post("/ask")
async def ask(body: Question, request: Request, response: Response, service: Service) -> dict:
    """Try the connected tools privately, without a meeting."""
    response.headers.update(security)
    ai = service.keys.ai
    if ai is None:
        raise HTTPException(409, "Set up an AI provider first")
    toolbox = Toolbox(service, in_meeting=False)
    try:
        async with asyncio.timeout(34):
            result = await answer_graph(request.app.state.http, ai.chat, toolbox).ainvoke(
                {"question": body.question, "transcript": [], "previous_answer": None})
    except Exception as failure:
        raise HTTPException(502, explain(failure)) from None
    return {"answer": result["answer"], "used": toolbox.used}
