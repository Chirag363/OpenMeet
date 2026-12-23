import asyncio
import html
import json
import secrets
from dataclasses import asdict
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from openmeet_api.core.config import TransportSettings
from openmeet_api.core.credentials import CredentialStore, ProviderKeys
from openmeet_api.features.knowledge.embeddings import EMBEDDING_MODEL
from openmeet_api.features.meetings.links import identify_platform
from openmeet_api.features.meetings.session import ActiveSessionError, Clip, Session, TransportProbe
from openmeet_api.transports.base import Status, TransportError
from openmeet_api.transports.recall.client import RecallTransport
from openmeet_api.transports.recall.events import parse_event, verify_delivery


router = APIRouter(prefix="/transport")
bearer = HTTPBearer(auto_error=False)
security = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
static_dir = Path(__file__).resolve().parents[2] / "static"
script_path = static_dir / "meeting-agent.js"
style_path = static_dir / "meeting-agent.css"


class StartMeeting(BaseModel):
    model_config = ConfigDict(extra="forbid")
    meeting_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2048)]
    bot_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] = "OpenMeet"
    knowledge_id: UUID | None = None


class PlaybackResult(BaseModel):
    played: bool = Field(strict=True)


def configured(request: Request) -> tuple[TransportSettings, TransportProbe]:
    if request.app.state.settings is None:
        raise HTTPException(503, "The transport test is not configured")
    return request.app.state.settings, request.app.state.probe


def authorized(credentials: HTTPAuthorizationCredentials | None, token: str) -> bool:
    return credentials is not None and secrets.compare_digest(
        credentials.credentials.encode(), token.encode()
    )


def admin(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> TransportProbe:
    settings, probe = configured(request)
    if not authorized(credentials, settings.admin_token):
        raise HTTPException(401, "Invalid operator credentials", headers={"WWW-Authenticate": "Bearer"})
    return probe


def credentials_store(request: Request) -> CredentialStore:
    return request.app.state.credentials


def provider_status(keys: CredentialStore) -> dict:
    return {
        "recall_configured": bool(keys.recall_api_key and keys.webhook_key),
        "openai_configured": bool(keys.openai_key),
        "recall_region": keys.recall_region,
        "can_save": keys.cipher is not None,
    }


async def get_session(probe: TransportProbe, session_id: UUID) -> Session:
    session = await probe.get(session_id)
    if session is None:
        raise HTTPException(404, "Unknown session")
    return session


async def agent(
    request: Request, session_id: UUID,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Session:
    _, probe = configured(request)
    session = await probe.get(session_id)
    if session is None or credentials is None or not session.authenticates(credentials.credentials):
        raise HTTPException(401, "Invalid agent credentials", headers={"WWW-Authenticate": "Bearer"})
    return session


async def bounded_body(request: Request, maximum: int) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > maximum:
            raise HTTPException(413, "Request body is too large")
        body.extend(chunk)
    return bytes(body)


def snapshot(session: Session) -> dict:
    if session.clip is not None:
        session.clip.expire()
    return {
        "id": session.id,
        "platform": session.platform,
        "name": session.name,
        "status": session.status,
        "knowledge_id": session.knowledge_id,
        "reason": session.reason,
        "provider_bot_id": session.bot_id,
        "agent_ready": session.agent_ready,
        "leave_accepted": session.leave_accepted,
        "can_release_join": session.can_release_join,
        "playback": session.clip.status if session.clip else None,
        "latest_question": session.latest_question,
        "skipped_question": session.skipped_question,
        "answer_question": session.answer_question,
        "answer": session.answer,
        "answer_status": session.answer_status,
        "answer_sources": session.answer_sources,
        "transcript": [
            asdict(utterance) for utterance in sorted(session.utterances, key=lambda utterance: utterance.start_seconds)
        ],
    }


@router.get("/settings", dependencies=[Depends(admin)])
async def read_settings(request: Request, response: Response) -> dict:
    response.headers.update(security)
    return provider_status(credentials_store(request)) | {
        "database_configured": request.app.state.db is not None,
        "knowledge_available": request.app.state.knowledge is not None,
    }


@router.put("/settings")
async def save_settings(
    request: Request, response: Response, probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    keys = credentials_store(request)
    body = await bounded_body(request, 4096)
    try:
        values = ProviderKeys.model_validate_json(body)
    except ValueError:
        raise HTTPException(422, "Check the provider keys, Recall region, and signing secret") from None
    if any(not session.status.terminal for session in probe.sessions.values()):
        raise HTTPException(409, "End the active meeting before replacing provider keys")
    try:
        keys.save(values)
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    except OSError:
        raise HTTPException(503, "OpenMeet could not save provider keys to its data directory") from None
    probe.transport = request.app.state.transport_override or RecallTransport(
        request.app.state.http, region=keys.recall_region, api_key=keys.recall_api_key,
    )
    response.headers.update(security)
    return provider_status(keys) | {
        "database_configured": request.app.state.db is not None,
        "knowledge_available": request.app.state.knowledge is not None,
    }


@router.post("/settings/check", dependencies=[Depends(admin)])
async def check_settings(request: Request, response: Response) -> dict:
    keys = credentials_store(request)
    client = request.app.state.http

    async def check(url: str, authorization: str) -> bool:
        try:
            result = await client.get(url, headers={"Authorization": authorization}, timeout=8)
            return result.is_success
        except httpx.RequestError:
            return False

    if not keys.recall_api_key or not keys.openai_key:
        raise HTTPException(409, "Set up both providers before checking connections")
    chat = quote(request.app.state.chat_model, safe="")
    speech = quote(request.app.state.speech_model, safe="")
    openai_auth = f"Bearer {keys.openai_key}"
    checks = {
        "recall": check(f"https://{keys.recall_region}.recall.ai/api/v1/bot/", f"Token {keys.recall_api_key}"),
        "text_model": check(f"https://api.openai.com/v1/models/{chat}", openai_auth),
        "speech_model": check(f"https://api.openai.com/v1/models/{speech}", openai_auth),
    }
    if request.app.state.knowledge:
        checks["embedding_model"] = check(f"https://api.openai.com/v1/models/{EMBEDDING_MODEL}", openai_auth)
    response.headers.update(security)
    return dict(zip(checks, await asyncio.gather(*checks.values()), strict=True))


@router.get("/sessions")
async def list_sessions(
    response: Response, probe: Annotated[TransportProbe, Depends(admin)],
) -> list[dict]:
    response.headers.update(security)
    if probe.store:
        return await probe.store.rows()
    return [{"id": item.id, "platform": item.platform, "status": item.status, "name": item.name}
            for item in reversed(probe.sessions.values())]


@router.put("/sessions/{session_id}", status_code=202)
async def start(
    session_id: UUID, body: StartMeeting, request: Request, response: Response,
    probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    response.headers.update(security)
    if not provider_status(credentials_store(request))["recall_configured"]:
        raise HTTPException(409, "Set up Recall before joining a meeting")
    try:
        platform = identify_platform(body.meeting_url)
    except ValueError:
        raise HTTPException(422, "Enter a Google Meet or Zoom HTTPS join link") from None
    if any(ord(char) < 32 for char in body.bot_name) or not any(char.isalnum() for char in body.bot_name):
        raise HTTPException(422, "Enter a bot name containing letters or numbers")
    if body.knowledge_id is not None:
        knowledge = request.app.state.knowledge
        if knowledge is None:
            raise HTTPException(409, "Knowledge bases are disabled")
        if not credentials_store(request).openai_key:
            raise HTTPException(409, "Set up OpenAI before using a knowledge base")
    try:
        return snapshot(await probe.start(session_id, body.meeting_url, platform, body.bot_name, body.knowledge_id))
    except ActiveSessionError as error:
        raise HTTPException(409, str(error)) from None


@router.get("/sessions/{session_id}")
async def inspect_session(
    session_id: UUID, response: Response, probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    response.headers.update(security)
    session = await get_session(probe, session_id)
    archive = await probe.store.archive(session_id) if probe.store else None
    return snapshot(session) | (archive or {})


@router.get("/sessions/{session_id}/transcript")
async def download_transcript(
    session_id: UUID, response: Response, probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    session = await get_session(probe, session_id)
    rows = await probe.store.transcript(session_id) if probe.store else snapshot(session)["transcript"]
    response.headers.update(security)
    return {"name": session.name, "platform": session.platform, "transcript": rows}


@router.delete("/sessions/{session_id}")
async def delete_archive(
    session_id: UUID, response: Response, probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    session = await get_session(probe, session_id)
    async with session.lock:
        if not probe.store or not await probe.store.delete(session_id):
            raise HTTPException(409, "Only archived meetings can be deleted")
        probe.sessions.pop(session_id, None)
    response.headers.update(security)
    return {"deleted": True}


@router.post("/sessions/{session_id}/summary/retry", status_code=202)
async def retry_summary(
    session_id: UUID, response: Response, probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    await get_session(probe, session_id)
    if not probe.store or not await probe.store.retry_summary(session_id):
        raise HTTPException(409, "A completed meeting with a transcript is required")
    response.headers.update(security)
    return {"queued": True}


@router.post("/sessions/{session_id}/stop", status_code=202)
async def stop(
    session_id: UUID, request: Request, response: Response,
    probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    response.headers.update(security)
    session = await get_session(probe, session_id)
    try:
        await probe.stop(session)
    except ActiveSessionError as error:
        raise HTTPException(409, str(error)) from None
    except TransportError:
        raise HTTPException(502, "The provider did not accept the leave request") from None
    finally:
        if session.status != Status.LISTENING:
            request.app.state.replies.cancel(session)
    return snapshot(session)


@router.post("/sessions/{session_id}/recover")
async def recover(
    session_id: UUID, request: Request, response: Response, probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    session = await get_session(probe, session_id)
    if not session.status.terminal:
        try:
            updated = await probe.recover(session)
        except TransportError:
            raise HTTPException(502, "Recall could not confirm the bot status") from None
        if updated is None:
            raise HTTPException(409, "Recall has yet to report a matching bot and status")
        request.app.state.replies.update(updated, credentials_store(request).openai_key)
    response.headers.update(security)
    return snapshot(session)


@router.post("/sessions/{session_id}/release-join")
async def release_join(
    session_id: UUID, response: Response, probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    session = await get_session(probe, session_id)
    try:
        released = await probe.release_join(session)
    except TransportError:
        raise HTTPException(502, "Recall could not confirm whether a matching bot exists") from None
    if not released:
        raise HTTPException(409, "The meeting cannot be released. Check the latest bot status.")
    response.headers.update(security)
    return snapshot(session)


@router.post("/sessions/{session_id}/audio", status_code=202)
async def enqueue_audio(
    session_id: UUID, request: Request, response: Response,
    probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    session = await get_session(probe, session_id)
    if request.headers.get("content-type") != "audio/mpeg":
        raise HTTPException(415, "Upload an audio/mpeg clip")
    audio = await bounded_body(request, 1024 * 1024)
    if not audio:
        raise HTTPException(422, "Upload a nonempty MP3 clip")
    if session.status != Status.LISTENING or not session.agent_ready:
        raise HTTPException(409, "Wait for the agent page and live transcription to be ready")
    if session.id in request.app.state.replies.tasks:
        raise HTTPException(409, "Wait for the current answer to finish")
    if session.clip is not None:
        session.clip.expire()
        if session.clip.status in ("queued", "delivered"):
            raise HTTPException(409, "Wait for the current clip to finish")
    session.clip = Clip(audio)
    response.headers.update(security)
    return {"clip_id": session.clip.id, "status": session.clip.status}


@router.post("/recall/{stream}", status_code=204)
async def ingest(stream: str, request: Request) -> Response:
    if stream not in ("lifecycle", "transcript"):
        raise HTTPException(404, "Unknown event stream")
    settings, probe = configured(request)
    body = await bounded_body(request, 256 * 1024)
    keys = credentials_store(request)
    key = keys.webhook_key
    prefix = "webhook"
    if stream == "lifecycle" and settings.legacy_lifecycle_key is not None and "svix-id" in request.headers:
        key, prefix = settings.legacy_lifecycle_key, "svix"
    if not key:
        raise HTTPException(503, "The webhook secret is not configured")
    delivery_id = verify_delivery(body, request.headers, key, header_prefix=prefix)
    if delivery_id is None:
        raise HTTPException(401, "Invalid provider signature")
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError("Expected an event object")
        event = parse_event(payload, delivery_id, lifecycle=stream == "lifecycle")
    except (ValueError, OverflowError):
        raise HTTPException(400, "Malformed provider event") from None
    if event is not None:
        session = await probe.receive(event)
        if session is not None:
            request.app.state.replies.update(session, keys.openai_key)
    return Response(status_code=204)


@router.get("/agent.js", include_in_schema=False)
async def agent_script() -> FileResponse:
    return FileResponse(script_path, media_type="text/javascript", headers=security)


@router.get("/agent.css", include_in_schema=False)
async def agent_style() -> FileResponse:
    return FileResponse(style_path, media_type="text/css", headers=security)


@router.get("/agent/{session_id}", include_in_schema=False)
async def agent_page(session_id: UUID, request: Request) -> HTMLResponse:
    _, probe = configured(request)
    session = await get_session(probe, session_id)
    title = html.escape(session.name)
    bars = "".join('<span class="bar"></span>' for _ in range(18))
    return HTMLResponse(
        f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · OpenMeet</title>
<link rel="stylesheet" href="/transport/agent.css">
</head>
<body data-state="listening">
<div class="backdrop" aria-hidden="true"></div>
<div class="grid-overlay" aria-hidden="true"></div>
<main class="stage">
<div class="mark" aria-hidden="true">
<svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
<defs>
<linearGradient id="om-ag" x1="4" y1="4" x2="28" y2="28" gradientUnits="userSpaceOnUse">
<stop stop-color="#13EF95"/>
<stop offset="1" stop-color="#149AFB"/>
</linearGradient>
</defs>
<rect x="4" y="13" width="3" height="6" rx="1.5" fill="url(#om-ag)"/>
<rect x="9.25" y="9" width="3" height="14" rx="1.5" fill="url(#om-ag)"/>
<rect x="14.5" y="5" width="3" height="22" rx="1.5" fill="url(#om-ag)"/>
<rect x="19.75" y="10" width="3" height="12" rx="1.5" fill="url(#om-ag)"/>
<rect x="25" y="13.5" width="3" height="5" rx="1.5" fill="url(#om-ag)"/>
</svg>
</div>
<div class="identity">
<h1>{title}</h1>
<p class="subtitle">AI meeting assistant · synthesized voice</p>
</div>
<div class="status-pill" role="status" aria-live="polite">
<span class="dot" aria-hidden="true"></span>
<span id="agent-status-text">Listening</span>
</div>
<div class="waveform" aria-hidden="true">{bars}</div>
<audio></audio>
</main>
<script src="/transport/agent.js" defer></script>
</body>
</html>""",
        headers={
            **security,
            "Content-Security-Policy": "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; media-src blob:; frame-ancestors 'none'; base-uri 'none'",
        },
    )


@router.get("/agent/{session_id}/audio", include_in_schema=False)
async def agent_audio(request: Request, session: Annotated[Session, Depends(agent)]) -> Response:
    if session.status.terminal or session.leave_requested:
        return Response(status_code=410, headers=security)
    delivery = session.take_clip()
    if delivery is None:
        request.app.state.replies.update(session, credentials_store(request).openai_key)
        return Response(status_code=204, headers=security)
    clip_id, data, media_type = delivery
    return Response(data, media_type=media_type, headers={**security, "OpenMeet-Clip-Id": str(clip_id)})


@router.post("/agent/{session_id}/audio/{clip_id}", include_in_schema=False, status_code=204)
async def acknowledge_audio(
    clip_id: UUID, result: PlaybackResult, session: Annotated[Session, Depends(agent)],
) -> Response:
    if session.clip and session.clip.id == clip_id and session.clip.status == "delivered":
        session.clip.status = "played" if result.played else "failed"
    return Response(status_code=204, headers=security)
