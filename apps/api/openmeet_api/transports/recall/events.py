import base64
import binascii
import hmac
import time
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from openmeet_api.transports.base import MeetingEvent, Status, StatusChange, Utterance


class Timestamp(BaseModel):
    relative: Annotated[float, Field(ge=0, allow_inf_nan=False)]


class Word(BaseModel):
    text: str
    start_timestamp: Timestamp
    end_timestamp: Timestamp | None = None


class Participant(BaseModel):
    id: int
    name: str | None = None


class Transcript(BaseModel):
    words: list[Word]
    participant: Participant


class Bot(BaseModel):
    id: UUID
    metadata: dict = Field(default_factory=dict)


class StatusData(BaseModel):
    updated_at: datetime
    sub_code: Annotated[str, StringConstraints(max_length=100)] | None = None


BOT_STATUSES = {
    "bot.ready": Status.JOINING,
    "bot.joining_call": Status.JOINING,
    "bot.in_waiting_room": Status.WAITING_ROOM,
    "bot.in_call_not_recording": Status.IN_CALL,
    "bot.recording_permission_allowed": Status.IN_CALL,
    "bot.recording_permission_denied": Status.CAPTURE_DENIED,
    "bot.in_call_recording": Status.LISTENING,
    "bot.call_ended": Status.ENDED,
    "bot.done": Status.ENDED,
    "bot.fatal": Status.FAILED,
}


def signing_key(secret: str) -> bytes:
    if not secret.startswith("whsec_"):
        raise ValueError("Expected a Recall webhook signing secret")
    decoded = base64.b64decode(secret.removeprefix("whsec_"), validate=True)
    if not decoded:
        raise ValueError("Expected a Recall webhook signing secret")
    return decoded


def verify_delivery(
    body: bytes, headers: Mapping[str, str], key: bytes, *,
    header_prefix: str = "webhook", now: float | None = None,
) -> str | None:
    delivery_id = headers.get(f"{header_prefix}-id", "")
    timestamp = headers.get(f"{header_prefix}-timestamp", "")
    signatures = headers.get(f"{header_prefix}-signature", "")
    if not delivery_id or len(delivery_id) > 200:
        return None
    if not timestamp.isascii() or not timestamp.isdecimal() or len(timestamp) > 12:
        return None
    if abs((time.time() if now is None else now) - int(timestamp)) > 300:
        return None

    signed_bytes = f"{delivery_id}.{timestamp}.".encode() + body
    expected = hmac.digest(key, signed_bytes, "sha256")
    for signature in signatures.split():
        version, _, encoded = signature.partition(",")
        if version != "v1":
            continue
        try:
            actual = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            continue
        if hmac.compare_digest(actual, expected):
            return delivery_id
    return None


def parse_event(payload: dict, delivery_id: str, *, lifecycle: bool) -> MeetingEvent | None:
    event_type = payload.get("event")
    if not isinstance(event_type, str):
        raise ValueError("Expected a Recall event type")
    if lifecycle:
        status = BOT_STATUSES.get(event_type)
        if status is None:
            return None
    elif event_type != "transcript.data":
        return None

    envelope = payload.get("data")
    if not isinstance(envelope, dict):
        raise ValueError("Expected a Recall event envelope")
    bot = Bot.model_validate(envelope.get("bot"))
    session_value = bot.metadata.get("openmeet_session_id")
    session_id = UUID(session_value) if isinstance(session_value, str) else None
    if lifecycle:
        change = StatusData.model_validate(envelope.get("data"))
        if change.updated_at.utcoffset() is None:
            raise ValueError("Expected a timezone in Recall lifecycle timestamp")
        return MeetingEvent(
            delivery_id, bot.id, session_id, StatusChange(status, change.updated_at, change.sub_code)
        )

    transcript = Transcript.model_validate(envelope.get("data"))
    words = [word for word in transcript.words if word.text.strip()]
    if not words:
        return None
    text = " ".join(word.text.strip() for word in words)
    last_timestamp = words[-1].end_timestamp
    return MeetingEvent(
        delivery_id, bot.id, session_id,
        Utterance(
            transcript.participant.id,
            transcript.participant.name,
            text,
            words[0].start_timestamp.relative,
            last_timestamp.relative if last_timestamp else None,
        ),
    )
