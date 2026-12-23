from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from openmeet_api import contracts
from openmeet_api.core.net import AddressError
from openmeet_api.features.actions.actions import Actions, Rejected
from openmeet_api.features.actions.store import NameTaken
from openmeet_api.features.connectors.servers import Effect
from openmeet_api.features.connectors.writes import Failed
from openmeet_api.features.meetings.routes import admin, security
from openmeet_api.gateway.policy import Visibility


def actions(request: Request, response: Response) -> Actions:
    response.headers.update(security)
    if request.app.state.actions is None:
        raise HTTPException(503, "Enable PostgreSQL to use actions")
    return request.app.state.actions


router = APIRouter(prefix="/transport", dependencies=[Depends(admin)])
Service = Annotated[Actions, Depends(actions)]


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fields: dict[str, Annotated[str, StringConstraints(max_length=10_000)]] | None = None


class PersonInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    aliases: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=200, pattern=r"^([^\s@]+@[^\s@]+)?$")
    github: str = Field(default="", max_length=40, pattern=r"^[\w-]*$")
    slack: str = Field(default="", max_length=20, pattern=r"^([UW][A-Z0-9]{6,})?$")


class ServerInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40, pattern=r"^\w[\w -]*$")]
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = Field(repr=False)
    token: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000, pattern=r"^[!-~]*$")] = Field(
        default="", repr=False)


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: Annotated[str, StringConstraints(max_length=300)]
    effect: Effect
    visibility: Visibility = "private_only"


def found[T](value: T | None, what: str) -> T:
    if not value:
        raise HTTPException(404, f"Unknown {what}")
    return value


@router.get("/actions")
async def list_actions(service: Service, meeting_id: UUID | None = None) -> list[contracts.Action]:
    return await service.store.all(meeting_id)


@router.post("/actions/{action_id}/approve")
async def approve(action_id: UUID, body: Approval, service: Service) -> contracts.Action:
    """Run it with these fields. The reply says how it ended, so this can take a while."""
    try:
        return await service.approve(action_id, body.fields)
    except Rejected as error:
        raise HTTPException(409, str(error)) from None


@router.post("/actions/{action_id}/reject")
async def reject(action_id: UUID, service: Service) -> contracts.Action:
    try:
        return await service.reject(action_id)
    except Rejected as error:
        raise HTTPException(409, str(error)) from None


@router.get("/people")
async def list_people(service: Service) -> list[contracts.Person]:
    return await service.people.all()


@router.post("/people", status_code=201)
async def add_person(body: PersonInput, service: Service) -> contracts.Person:
    try:
        return await service.people.add(**body.model_dump())
    except NameTaken:
        raise HTTPException(409, "That name is already in the list") from None


@router.put("/people/{person_id}")
async def change_person(person_id: UUID, body: PersonInput, service: Service) -> contracts.Person:
    try:
        return found(await service.people.update(person_id, **body.model_dump()), "person")
    except NameTaken:
        raise HTTPException(409, "That name is already in the list") from None


@router.delete("/people/{person_id}")
async def remove_person(person_id: UUID, service: Service) -> contracts.Deleted:
    return {"deleted": found(await service.people.delete(person_id), "person")}


@router.get("/tool-servers")
async def list_servers(service: Service) -> list[contracts.ToolServer]:
    return await service.servers.all()


@router.post("/tool-servers", status_code=201)
async def add_server(body: ServerInput, service: Service) -> contracts.ToolServer:
    try:
        return await service.servers.add(body.name, body.url, body.token)
    except (Failed, AddressError) as error:
        raise HTTPException(409, str(error)) from None


@router.post("/tool-servers/{server_id}/refresh")
async def refresh_server(server_id: UUID, service: Service) -> contracts.ToolServer:
    try:
        return found(await service.servers.refresh(server_id), "server")
    except (Failed, AddressError) as error:
        raise HTTPException(409, str(error)) from None


@router.put("/tool-servers/{server_id}/tools")
async def rate_tool(server_id: UUID, body: Rating, service: Service) -> contracts.ToolServer:
    return found(await service.servers.rate(server_id, body.tool, body.effect, body.visibility), "tool")


@router.delete("/tool-servers/{server_id}")
async def remove_server(server_id: UUID, service: Service) -> contracts.Deleted:
    return {"deleted": found(await service.servers.delete(server_id), "server")}
