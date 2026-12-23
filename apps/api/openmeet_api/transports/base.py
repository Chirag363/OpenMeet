from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID


class Platform(StrEnum):
    GOOGLE_MEET = "google_meet"
    ZOOM = "zoom"


class Status(StrEnum):
    STARTING = "starting"
    JOIN_UNCONFIRMED = "join_unconfirmed"
    JOINING = "joining"
    WAITING_ROOM = "waiting_room"
    IN_CALL = "in_call"
    LISTENING = "listening"
    CAPTURE_DENIED = "capture_denied"
    STOPPING = "stopping"
    ENDED = "ended"
    FAILED = "failed"

    @property
    def terminal(self) -> bool:
        return self in (Status.ENDED, Status.FAILED)


@dataclass(frozen=True)
class BotSpec:
    session_id: UUID
    meeting_url: str
    platform: Platform
    name: str
    transcript_url: str
    agent_url: str


class TransportError(Exception):
    def __init__(self, *, uncertain: bool = False):
        super().__init__("Meeting provider request failed")
        self.uncertain = uncertain


class MeetingTransport(Protocol):
    async def join(self, spec: BotSpec) -> UUID: ...

    async def leave(self, bot_id: UUID) -> None: ...

    async def start_screenshare(self, bot_id: UUID, url: str) -> None: ...

    async def stop_screenshare(self, bot_id: UUID) -> None: ...

    async def recover(self, session_id: UUID, bot_id: UUID | None) -> "MeetingEvent | None": ...


@dataclass(frozen=True)
class Utterance:
    speaker_id: int
    speaker: str | None
    text: str
    start_seconds: float
    end_seconds: float | None


@dataclass(frozen=True)
class StatusChange:
    status: Status
    occurred_at: datetime
    reason: str | None


@dataclass(frozen=True)
class MeetingEvent:
    delivery_id: str
    bot_id: UUID
    session_id: UUID | None
    content: Utterance | StatusChange
