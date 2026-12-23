import asyncio
import json
import secrets
import time
from dataclasses import asdict
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from openmeet_api.core.ai import PROVIDERS, Endpoint, complete, explain
from openmeet_api.core.config import TransportSettings
from openmeet_api.core.credentials import CredentialStore, ProviderKeys
from openmeet_api.features.agent.speech import synthesize
from openmeet_api.features.knowledge.embeddings import embed
from openmeet_api.features.meetings.conversation import asks_to_stop
from openmeet_api.features.meetings.links import identify_platform
from openmeet_api.features.meetings.replies import trace
from openmeet_api.features.meetings.screens import STATIC
from openmeet_api.features.meetings.session import ActiveSessionError, Clip, Session, TransportProbe
from openmeet_api.transports.base import Status, TransportError, Utterance
from openmeet_api.transports.recall.client import RecallTransport
from openmeet_api.transports.recall.events import parse_event, verify_delivery


router = APIRouter(prefix="/transport")
bearer = HTTPBearer(auto_error=False)
security = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
INVALID_SETTINGS = "Check the provider keys, models, Recall region, and signing secret"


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


def settings_status(request: Request) -> dict:
    keys = credentials_store(request)
    ai = keys.ai
    return {
        "recall_configured": bool(keys.recall_api_key and keys.webhook_key),
        "recall_region": keys.recall_region,
        "can_save": keys.cipher is not None,
        "database_configured": request.app.state.db is not None,
        "knowledge_available": request.app.state.knowledge is not None,
        "ai_configured": ai is not None,
        "speech_configured": bool(ai and ai.speech),
        "embedding_configured": keys.embedding is not None,
        "ai": {
            job: endpoint and {"provider": endpoint.provider, "model": endpoint.model}
            for job, endpoint in (("chat", ai and ai.chat), ("speech", ai and ai.speech), ("embedding", keys.embedding))
        },
        "choices": keys.saved.model_dump(include={
            "chat_provider", "chat_model", "speech_provider", "embedding_provider", "custom_base_url", "wake_names",
        }),
        "providers": [
            {"id": name, "label": item.label, "configured": keys.has_provider(name),
             "chat": item.chat, "speech": item.speech, "embedding": item.embedding}
            for name, item in PROVIDERS.items()
        ],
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
        "answer_ms": session.answer_ms,
        "sharing": session.sharing,
        "transcript": [
            asdict(utterance) for utterance in sorted(session.utterances, key=lambda utterance: utterance.start_seconds)
        ],
    }


@router.get("/settings", dependencies=[Depends(admin)])
async def read_settings(request: Request, response: Response) -> dict:
    response.headers.update(security)
    return settings_status(request)


@router.put("/settings")
async def save_settings(
    request: Request, response: Response, probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    keys = credentials_store(request)
    body = await bounded_body(request, 8192)
    try:
        values = ProviderKeys.model_validate_json(body)
    except ValueError:
        raise HTTPException(422, INVALID_SETTINGS) from None
    if any(not session.status.terminal for session in probe.sessions.values()):
        raise HTTPException(409, "End the active meeting before replacing provider keys")
    try:
        keys.save(values)
    except ValidationError:
        raise HTTPException(422, INVALID_SETTINGS) from None
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    except OSError:
        raise HTTPException(503, "OpenMeet could not save provider keys to its data directory") from None
    probe.transport = request.app.state.transport_override or RecallTransport(
        request.app.state.http, region=keys.recall_region, api_key=keys.recall_api_key,
    )
    response.headers.update(security)
    return settings_status(request)


async def check_public_url(request: Request) -> None:
    """Fetch our own script through the public URL, the same path the bot's browser takes."""
    client, url = request.app.state.http, request.app.state.settings.public_url
    script = f"{url}/transport/agent.js"
    try:
        try:
            result = await client.get(script, timeout=10)
        except httpx.ConnectError:
            # A local DNS server can lag behind a new tunnel address that Recall already sees. Ask a public one.
            host = httpx.URL(url).host
            found = await client.get(
                "https://1.1.1.1/dns-query", params={"name": host, "type": "A"},
                headers={"Accept": "application/dns-json"}, timeout=5)
            address = next(item["data"] for item in found.json().get("Answer", []) if item["type"] == 1)
            result = await client.get(
                httpx.URL(script).copy_with(host=address), headers={"Host": host},
                extensions={"sni_hostname": host}, timeout=10)
    except (httpx.RequestError, StopIteration, ValueError, KeyError):
        raise ValueError(f"{url} is not reachable. Start your tunnel and update OPENMEET_PUBLIC_URL.") from None
    if result.content != (STATIC / "meeting-agent.js").read_bytes():
        raise ValueError(f"{url} does not lead to this OpenMeet server. Update OPENMEET_PUBLIC_URL to your tunnel URL.")


async def check_recall(client: httpx.AsyncClient, region: str, key: str) -> None:
    result = await client.get(
        f"https://{region}.recall.ai/api/v1/bot/", headers={"Authorization": f"Token {key}"}, timeout=8,
    )
    result.raise_for_status()


async def check_chat(client: httpx.AsyncClient, endpoint: Endpoint) -> None:
    await complete(client, endpoint, "Reply with one word.", "Say ready.", max_tokens=1000, timeout=20)


async def check_speech(client: httpx.AsyncClient, endpoint: Endpoint) -> None:
    if endpoint.provider != "gemini":
        await synthesize(client, endpoint, "Ready.")
        return
    # Look the model up instead of speaking: the free tier allows about 10 voice requests a day.
    result = await client.get(
        f"https://generativelanguage.googleapis.com/v1beta/models/{endpoint.model}",
        headers={"x-goog-api-key": endpoint.key}, timeout=8,
    )
    result.raise_for_status()


class KeyTest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, str_strip_whitespace=True)
    provider: Annotated[str, StringConstraints(max_length=20)]
    key: Annotated[str, StringConstraints(max_length=512, pattern=r"^[!-~]*$")] = Field(default="", repr=False)
    model: Annotated[str, StringConstraints(max_length=120, pattern=r"^[!-~]*$")] = ""
    base_url: Annotated[str, StringConstraints(max_length=300)] = ""
    region: str = ""


@router.post("/settings/test", dependencies=[Depends(admin)])
async def test_key(request: Request, response: Response) -> dict:
    """Try one key without saving it. A blank key tests the saved one."""
    response.headers.update(security)
    try:
        body = KeyTest.model_validate_json(await bounded_body(request, 4096))
        # Reuse the save rules, so the region and custom URL are validated the same way.
        values = ProviderKeys(recall_region=body.region, custom_base_url=body.base_url)
    except ValueError:
        raise HTTPException(422, INVALID_SETTINGS) from None
    keys, client = credentials_store(request), request.app.state.http
    start = time.monotonic()
    try:
        if body.provider == "recall":
            key = body.key or keys.recall_api_key
            if not key:
                raise ValueError("Enter a key to test")
            await check_recall(client, values.recall_region or keys.recall_region, key)
        elif body.provider in ("composio", "treg"):
            key = body.key or getattr(keys.saved, f"{body.provider}_key")
            if not key:
                raise ValueError("Enter a key to test")
            await request.app.state.connectors.check(body.provider, key)
        elif provider := PROVIDERS.get(body.provider):
            key = body.key or keys.ai_key(body.provider)
            url = provider.base_url or values.custom_base_url
            model = body.model or provider.chat
            if body.provider == "custom" and not (url and model):
                raise ValueError("Enter the base URL and model first")
            if body.provider != "custom" and not key:
                raise ValueError("Enter a key to test")
            await check_chat(client, Endpoint(body.provider, model, key, url))
        else:
            raise ValueError("Unknown provider")
    except Exception as error:
        return {"ok": False, "detail": explain(error)}
    return {"ok": True, "detail": f"Works. Replied in {time.monotonic() - start:.1f}s"}


@router.post("/settings/check", dependencies=[Depends(admin)])
async def check_settings(request: Request, response: Response) -> dict:
    keys = credentials_store(request)
    client = request.app.state.http
    ai = keys.ai
    if not keys.recall_api_key or ai is None:
        raise HTTPException(409, "Set up Recall and an AI provider before checking connections")

    # Real requests where they are cheap, so a pass means the feature works.
    checks = {
        "public_url": check_public_url(request),
        "recall": check_recall(client, keys.recall_region, keys.recall_api_key),
        "text_model": check_chat(client, ai.chat),
    }
    if ai.speech:
        checks["speech_model"] = check_speech(client, ai.speech)
    if request.app.state.knowledge and ai.embedding:
        checks["embedding_model"] = embed(client, ai.embedding, ["ready"])
    results = dict(zip(checks, await asyncio.gather(*checks.values(), return_exceptions=True), strict=True))
    response.headers.update(security)
    return {name: not isinstance(result, Exception) for name, result in results.items()} | {
        "errors": {name: explain(result) for name, result in results.items() if isinstance(result, Exception)},
    }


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
    if not (credentials_store(request).recall_api_key and credentials_store(request).webhook_key):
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
        if credentials_store(request).embedding is None:
            raise HTTPException(409, "Set up an OpenAI or Gemini key before using a knowledge base")
    if request.app.state.transport_override is None:
        # A wrong public URL makes the bot show someone else's page and hear nothing, so stop before joining.
        try:
            await check_public_url(request)
        except ValueError as error:
            raise HTTPException(409, f"Recall cannot reach OpenMeet. {error}") from None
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


@router.post("/sessions/{session_id}/share")
@router.delete("/sessions/{session_id}/share")
async def share_screen(
    session_id: UUID, request: Request, response: Response, probe: Annotated[TransportProbe, Depends(admin)],
) -> dict:
    response.headers.update(security)
    session = await get_session(probe, session_id)
    if session.status != Status.LISTENING or session.bot_id is None:
        raise HTTPException(409, "Wait until the bot is listening in the call")
    share = request.method == "POST"
    try:
        if share:
            await probe.transport.start_screenshare(
                session.bot_id, f"{probe.public_url}/transport/stage/{session.id}#{session.stage_token}")
        else:
            await probe.transport.stop_screenshare(session.bot_id)
    except TransportError:
        raise HTTPException(502, "Recall could not change screen sharing. Check that the host allows it.") from None
    session.sharing = share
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
        request.app.state.replies.update(updated, credentials_store(request).ai)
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
            replies = request.app.state.replies
            if isinstance(event.content, Utterance) and asks_to_stop(event.content, session.names, session.talking_with):
                await replies.stop(session)
            replies.update(session, keys.ai)
    return Response(status_code=204)


@router.get("/agent/{session_id}/audio", include_in_schema=False)
async def agent_audio(request: Request, session: Annotated[Session, Depends(agent)]) -> Response:
    if session.status.terminal or session.leave_requested:
        return Response(status_code=410, headers=security)
    delivery = session.take_clip()
    if delivery is None:
        request.app.state.replies.update(session, credentials_store(request).ai)
        return Response(status_code=204, headers=security)
    clip_id, data, media_type = delivery
    return Response(data, media_type=media_type, headers={**security, "OpenMeet-Clip-Id": str(clip_id)})


@router.post("/agent/{session_id}/audio/{clip_id}", include_in_schema=False, status_code=204)
async def acknowledge_audio(
    clip_id: UUID, result: PlaybackResult, session: Annotated[Session, Depends(agent)],
) -> Response:
    if session.clip and session.clip.id == clip_id and session.clip.status == "delivered":
        session.clip.status = "played" if result.played else "failed"
        trace("playback", session, session.clip.question_id, played=result.played)
    return Response(status_code=204, headers=security)
