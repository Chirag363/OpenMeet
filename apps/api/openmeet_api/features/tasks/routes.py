import os
import secrets
import time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from openmeet_api import contracts
from openmeet_api.features.meetings.routes import admin, bearer, security
from openmeet_api.features.tasks.store import NameTaken
from openmeet_api.features.tasks.tasks import AT_ONCE, TOOL_GROUPS, Refused, Tasks


def tasks(request: Request, response: Response) -> Tasks:
    response.headers.update(security)
    if request.app.state.tasks is None:
        raise HTTPException(503, "Enable PostgreSQL to use background tasks")
    return request.app.state.tasks


router = APIRouter(prefix="/transport", dependencies=[Depends(admin)])
Service = Annotated[Tasks, Depends(tasks)]


class Words(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class SpecialistInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    # The name is said aloud, so keep it to plain words.
    name: str = Field(max_length=40, pattern=r"^\w[\w -]*$")
    purpose: str = Field(min_length=1, max_length=200)
    instructions: str = Field(min_length=1, max_length=4000)
    tools: list[str] = []
    repository: str = Field(default="", max_length=200, pattern=r"^([\w.-]+/[\w.-]+)?$")
    minutes: int = Field(default=10, ge=1, le=120)
    max_tokens: int = Field(default=300_000, ge=10_000, le=5_000_000)
    enabled: bool = True

    @field_validator("tools")
    @classmethod
    def known(cls, value: list[str]) -> list[str]:
        if unknown := set(value) - set(TOOL_GROUPS):
            raise ValueError(f"Unknown tools: {', '.join(sorted(unknown))}")
        return [name for name in TOOL_GROUPS if name in value]


class NewSpecialist(SpecialistInput):
    kind: Literal["tools", "code"] = "tools"


def shown(task: dict) -> dict:
    return task | {"temporary": (task["specialist"] or {}).get("kind") == "temporary", "drafts": task.get("drafts", 0)}


async def _task(operation) -> dict:
    try:
        return shown(await operation)
    except Refused as error:
        raise HTTPException(409, str(error)) from None


@router.get("/tasks")
async def list_tasks(service: Service, meeting_id: UUID | None = None) -> list[contracts.Task]:
    return [shown(task) for task in await service.store.all(meeting_id)]


@router.post("/tasks/{task_id}/change")
async def change_task(task_id: UUID, body: Words, service: Service) -> contracts.Task:
    """Pass on a change, or the answer to its question. One that has ended starts again with it."""
    return await _task(service.pass_on(task_id, body.text))


@router.post("/tasks/{task_id}/retry")
async def retry_task(task_id: UUID, service: Service) -> contracts.Task:
    return await _task(service.retry(task_id))


@router.post("/tasks/{task_id}/stop")
async def stop_task(task_id: UUID, service: Service) -> contracts.Task:
    return await _task(service.stop(task_id))


@router.post("/tasks/{task_id}/approve")
async def approve_task(task_id: UUID, service: Service) -> contracts.Task:
    """Publish the change under review."""
    return await _task(service.approve(task_id))


@router.post("/tasks/{task_id}/keep", status_code=201)
async def keep_agent(task_id: UUID, service: Service) -> contracts.Specialist:
    """Save the temporary agent of a task as a specialist, with the same tools."""
    task = await service.store.get(task_id)
    if task is None or (task["specialist"] or {}).get("kind") != "temporary":
        raise HTTPException(409, "Only a temporary agent can be saved")
    spec = task["specialist"]
    return await _saved(service.specialists.add(
        kind="tools", name=task["agent"], purpose=task["title"], instructions=spec["instructions"], tools=spec["tools"],
        minutes=spec["minutes"], max_tokens=spec["max_tokens"]))


@router.get("/specialists")
async def list_specialists(service: Service) -> contracts.Crew:
    return {"specialists": await service.specialists.all(), "coder_ready": service.coder_ready}


async def _saved(operation) -> dict:
    try:
        row = await operation
    except NameTaken:
        raise HTTPException(409, "Another specialist already has that name") from None
    if row is None:
        raise HTTPException(404, "Unknown specialist")
    return row


@router.post("/specialists", status_code=201)
async def add_specialist(body: NewSpecialist, service: Service) -> contracts.Specialist:
    return await _saved(service.specialists.add(**body.model_dump()))


@router.put("/specialists/{specialist_id}")
async def change_specialist(specialist_id: UUID, body: SpecialistInput, service: Service) -> contracts.Specialist:
    """Work that has already started keeps the instructions it began with."""
    return await _saved(service.specialists.update(specialist_id, **body.model_dump()))


@router.delete("/specialists/{specialist_id}")
async def remove_specialist(specialist_id: UUID, service: Service) -> contracts.Deleted:
    if not await service.specialists.delete(specialist_id):
        raise HTTPException(404, "Unknown specialist")
    return {"deleted": True}


def coder(
    service: Service, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Tasks:
    """Only the coding service has this token, and it opens nothing else."""
    token = os.getenv("OPENMEET_RUNNER_TOKEN", "")
    if not token or credentials is None or not secrets.compare_digest(credentials.credentials.encode(), token.encode()):
        raise HTTPException(401, "Invalid runner token", headers={"WWW-Authenticate": "Bearer"})
    service.coder_seen = time.monotonic()
    return service


runner = APIRouter(prefix="/runner")
Coder = Annotated[Tasks, Depends(coder)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=8000)]
Link = Annotated[str, StringConstraints(max_length=500, pattern=r"^(https://\S+)?$")]
State = dict[Annotated[str, StringConstraints(max_length=40)], Annotated[str, StringConstraints(max_length=200)] | int | None]


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    progress: Annotated[str, StringConstraints(max_length=500)] = ""
    question: Annotated[str, StringConstraints(max_length=1000)] = ""
    state: State = {}


class Ending(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["done", "review", "failed"]
    result: Text
    link: Link = ""
    preview: Link = ""
    state: State = {}


async def _coding(service: Tasks, task_id: UUID) -> dict:
    task = await service.store.get(task_id)
    if task is None or task["runner"] != "code":
        raise HTTPException(404, "Unknown task")
    return task


@runner.post("/claim")
async def claim_task(service: Coder) -> contracts.RunnerTask | None:
    task = await service.store.claim("code", AT_ONCE)
    if task is None:
        return None
    service.announce(task)
    return task | {name: task["specialist"][name] for name in ("instructions", "repository", "minutes")}


@runner.post("/tasks/{task_id}")
async def check_in(task_id: UUID, body: CheckIn, service: Coder) -> contracts.RunnerNews:
    """The service calls this every few seconds. The reply says whether to go on, and what people added."""
    await _coding(service, task_id)
    task, news = await service.store.check_in(task_id, **body.model_dump())
    if task is None:
        raise HTTPException(404, "Unknown task")
    if body.progress or body.question:
        service.announce(task)
    if body.question and task["status"] == "waiting":
        await service.ask(task, body.question)
    return {"status": task["status"], "news": news}


@runner.post("/tasks/{task_id}/finish")
async def finish_task(task_id: UUID, body: Ending, service: Coder) -> contracts.RunnerNews:
    await _coding(service, task_id)
    task = await service.finish(task_id, **body.model_dump())
    return {"status": task["status"] if task else "stopped", "news": []}
