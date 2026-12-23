from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, StringConstraints

from openmeet_api import contracts
from openmeet_api.console import COOKIE, COOKIE_PATH
from openmeet_api.features.auth.signins import LIFETIME, SignIn, SignIns
from openmeet_api.features.meetings.routes import (
    admin, authorized, bearer, bounded_body, configured, security, settings_status,
)


router = APIRouter()


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    token: Annotated[str, StringConstraints(max_length=512)]
    device: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""


async def _sign_in(request: Request) -> tuple[SignIn, str]:
    settings, _ = configured(request)
    try:
        body = Login.model_validate_json(await bounded_body(request, 2048))
    except ValueError:
        raise HTTPException(422, "Enter the operator token") from None
    if not authorized(HTTPAuthorizationCredentials(scheme="Bearer", credentials=body.token), settings.admin_token):
        raise HTTPException(401, "That is not the operator token")
    return await request.app.state.signins.create("".join(char for char in body.device if char.isprintable()))


@router.post("/transport/login")
async def sign_in(request: Request, response: Response) -> contracts.SignedIn:
    """For apps. Trades the operator token for one that can be revoked alone."""
    response.headers.update(security)
    item, token = await _sign_in(request)
    return {"token": token, "expires_at": item.expires_at}


@router.post("/api/workspace/login")
async def sign_in_browser(request: Request, response: Response) -> contracts.Settings:
    """The browser never sees its token. It is kept in a cookie that scripts cannot read."""
    response.headers.update(security)
    _, token = await _sign_in(request)
    response.set_cookie(
        COOKIE, token, max_age=int(LIFETIME.total_seconds()), path=COOKIE_PATH, httponly=True, samesite="strict",
        secure=request.headers.get("origin", "").startswith("https://"))
    return settings_status(request)


@router.post("/api/workspace/logout")
async def sign_out_browser(request: Request, response: Response) -> contracts.Deleted:
    response.headers.update(security)
    signins: SignIns = request.app.state.signins
    if signins and (item := signins.find(request.cookies.get(COOKIE, ""))):
        await signins.end(item.id)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
    return {"deleted": True}


@router.get("/transport/signins", dependencies=[Depends(admin)])
async def list_signins(
    request: Request, response: Response, credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
) -> list[contracts.SignIn]:
    response.headers.update(security)
    signins: SignIns = request.app.state.signins
    current = signins.find(credentials.credentials)
    return [{"id": item.id, "device": item.device, "created_at": item.created_at, "expires_at": item.expires_at,
             "current": item is current} for item in signins.list()]


@router.delete("/transport/signins/{signin_id}", dependencies=[Depends(admin)])
async def end_signin(signin_id: UUID, request: Request, response: Response) -> contracts.Deleted:
    response.headers.update(security)
    if not await request.app.state.signins.end(signin_id):
        raise HTTPException(404, "That sign-in has already ended")
    return {"deleted": True}
