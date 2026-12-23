import asyncio
import hashlib
import hmac
import secrets
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from openmeet_api.features.meetings.conversation import (
    addressed_question, asks_to_stop, calls, only_named, question_for, reply_to_offer,
)
from openmeet_api.features.meetings.links import meeting_key
from openmeet_api.gateway.agents import RemoteAgent
from openmeet_api.harness import EventBus, Handover, Turn, without_citations
from openmeet_api.transports.base import BotSpec, MeetingEvent, MeetingTransport, Platform, Status, StatusChange
from openmeet_api.transports.base import TransportError, Utterance

if TYPE_CHECKING:
    from openmeet_api.features.meetings.store import MeetingStore


JOIN_RECOVERY_GRACE = timedelta(minutes=2)
OFFER_REPLY = timedelta(minutes=2)  # After this, "not now" is about something else.


@dataclass
class Clip:
    data: bytes
    media_type: str = "audio/mpeg"
    id: UUID = field(default_factory=uuid4)
    question_id: str | None = None
    turn: Turn | None = None
    status: str = "queued"
    expires_at: float = field(default_factory=lambda: time.monotonic() + 60)

    @property
    def active(self) -> bool:
        return self.status in ("queued", "delivered")

    @property
    def overdue(self) -> bool:
        return time.monotonic() >= self.expires_at


@dataclass
class Session:
    id: UUID
    platform: Platform
    name: str
    url_digest: bytes
    agent_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    agent_token_digest: bytes = b""
    knowledge_id: UUID | None = None
    status: Status = Status.STARTING
    bot_id: UUID | None = None
    reason: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime | None = None
    leave_requested: bool = False
    leave_in_progress: bool = False
    leave_accepted: bool = False
    last_agent_poll: float | None = None
    clip: Clip | None = None
    utterances: deque[Utterance] = field(default_factory=lambda: deque(maxlen=300))
    deliveries: deque[str] = field(default_factory=lambda: deque(maxlen=2048))
    latest_question: str | None = None
    latest_question_start: float = -1
    question_delivery_id: str | None = None
    question_received_at: datetime | None = None
    greeting_id: str | None = None  # The pending question is only the bot's name. A real question replaces it.
    talking_with: tuple[int, float] | None = None
    aliases: tuple[str, ...] = ()
    skipped_question: str | None = None
    attempted_question_id: str | None = None
    answer_question: str | None = None
    answer: str | None = None
    answer_status: str | None = None
    answer_sources: list[dict] = field(default_factory=list)
    answer_by: str = ""  # Whom the answer speaks for. Blank for OpenMeet itself.
    answer_ms: int | None = None  # From hearing the question to having audio ready.
    sharing: bool = False
    agents: dict[str, RemoteAgent] = field(default_factory=dict)  # Outside agents sharing this bot.
    started_by: str | None = None  # The agent that sent the bot. The operator, if blank.
    addressee: str | None = None  # The agent whose name was last called. Blank means the bot itself.
    handover: Handover | None = None
    standing_in: bool = False  # The pending question was for the person who stepped out.
    turns: list[Turn] = field(default_factory=list)
    heard_at: float | None = None
    announced: Status | None = None  # The last status published to the event bus.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def __post_init__(self):
        if not self.agent_token_digest:
            self.agent_token_digest = hashlib.sha256(self.agent_token.encode()).digest()

    def authenticates(self, token: str) -> bool:
        return secrets.compare_digest(self.agent_token_digest, hashlib.sha256(token.encode()).digest())

    @property
    def stage_token(self) -> str:
        """Opens the shared screen page only. It is shown to a meeting, so it must not work as the agent token."""
        return hmac.digest(self.agent_token_digest, b"openmeet-stage", "sha256").hex()

    def authenticates_stage(self, token: str) -> bool:
        return secrets.compare_digest(self.stage_token.encode(), token.encode())

    @property
    def names(self) -> tuple[str, ...]:
        """Everything people can call. The bot's own name comes first."""
        return (self.name, *self.aliases, *(agent.name for agent in self.agents.values() if agent.available()))

    def called(self, utterance: Utterance) -> str | None:
        """Which agent was called by name: its ID, blank for the bot itself, or None if nobody was."""
        for agent in self.agents.values():
            if agent.available() and calls(utterance, [agent.name]):
                return agent.id
        return "" if calls(utterance, (self.name, *self.aliases)) else None

    @property
    def offer(self) -> Turn | None:
        """What OpenMeet last offered to share, while someone may still be answering that."""
        latest = next((turn for turn in reversed(self.turns) if turn.kind == "offer"), None)
        if latest and latest.status in ("queued", "speaking", "spoken", "shown") and (
                datetime.now(timezone.utc) - latest.created_at < OFFER_REPLY):
            return latest
        return None

    def offer_reply(self, utterance: Utterance) -> bool | None:
        return reply_to_offer(utterance, self.names) if self.offer else None

    def screen(self) -> dict:
        """The public state of the conversation, for the pages people in the call can see."""
        clip = self.clip if self.clip and self.clip.active else None
        if clip and clip.status == "delivered":
            state = "speaking"
        elif clip or self.answer_status in ("pending", "thinking", "preparing_audio"):
            state = "thinking"
        elif self.answer_status == "audio_failed":
            state = "silent"  # No voice, so the answer stays on screen to be read.
        else:
            state = "listening"
        # Until its own answer exists, a new question must not appear above the previous answer.
        current = self.answer if self.answer_question == self.latest_question else None
        work = next((turn for turn in self.turns if turn.status == "on_screen"), None)
        return {
            "work": work and {"title": work.title, "text": work.text, "by": work.agent},
            "state": state,
            "clip": str(clip.id) if clip and clip.status == "delivered" else None,
            "question": self.latest_question,
            "answer": without_citations(current) if current else None,
            "by": self.answer_by if current else "",
            "sources": self.answer_sources if current else [],
            "captions": [
                {"speaker": turn.speaker or "Participant", "text": turn.text} for turn in list(self.utterances)[-2:]
            ],
        }

    @property
    def agent_ready(self) -> bool:
        return (
            not self.status.terminal
            and self.last_agent_poll is not None
            and time.monotonic() - self.last_agent_poll < 10
        )

    @property
    def can_release_join(self) -> bool:
        return (
            self.status == Status.JOIN_UNCONFIRMED and self.bot_id is None
            and datetime.now(timezone.utc) - self.created_at >= JOIN_RECOVERY_GRACE
        )

    def take_clip(self) -> Clip | None:
        self.last_agent_poll = time.monotonic()
        if self.clip is None or self.status != Status.LISTENING:
            return None
        if self.clip.status != "queued":
            return None
        taken = replace(self.clip)
        self.clip.data = b""
        self.clip.status = "delivered"
        return taken

    def detect_question(self, utterance: Utterance) -> tuple[str, str] | None:
        if self.status.terminal or self.leave_requested or utterance.start_seconds < self.latest_question_start:
            return None
        if asks_to_stop(utterance, self.names, self.talking_with) or self.offer_reply(utterance) is not None:
            return None
        previous = self.utterances[-1] if self.utterances else None
        question = self._for_absent(utterance) or addressed_question(
            utterance, self.names, previous, self.talking_with)
        if question is None:
            if not only_named(utterance, self.names) or self.question_delivery_id:
                return None
            question = utterance.text.strip()
        # A question asked while the last answer is still being spoken waits its turn. See Floor.update.
        busy = self.question_delivery_id is not None and self.question_delivery_id != self.greeting_id
        return question, "skipped_busy" if busy else "pending"

    def _for_absent(self, utterance: Utterance) -> str | None:
        return question_for(utterance, self.handover.person, self.name) if self.handover else None

    def apply(self, event: MeetingEvent, received_at: datetime, question: tuple[str, str] | None) -> None:
        self.deliveries.append(event.delivery_id)
        change = event.content
        if isinstance(change, Utterance):
            self.utterances.append(change)
            self.heard_at = time.monotonic()
            if question:
                text, state = question
                called = self.called(change)
                if state != "skipped_busy":
                    if called is not None:
                        self.addressee, self.standing_in = called, False
                    elif self._for_absent(change):
                        self.standing_in = True
                self.talking_with = (change.speaker_id, change.start_seconds)
                if state == "skipped_busy":
                    self.skipped_question = text
                else:
                    self.latest_question = text
                    self.latest_question_start = change.start_seconds
                    self.question_delivery_id = event.delivery_id
                    self.greeting_id = event.delivery_id if only_named(change, self.names) else None
                    self.question_received_at = received_at
                    self.answer_status = "pending"
        else:
            self._apply_status(change)

    def _apply_status(self, change: StatusChange) -> None:
        if self.status.terminal or (self.updated_at is not None and change.occurred_at < self.updated_at):
            return
        self.updated_at = change.occurred_at
        self.status = change.status
        if self.leave_requested and not change.status.terminal:
            self.status = Status.STOPPING
        if change.reason is not None or not change.status.terminal:
            self.reason = change.reason
        if self.status.terminal and self.question_delivery_id:
            self.question_delivery_id = None
            self.question_received_at = None
            self.answer_status = "interrupted"


class ActiveSessionError(Exception):
    pass


def digest(meeting_url: str) -> bytes:
    """The same for every link to one meeting. The link itself is never stored."""
    return hashlib.sha256(meeting_key(meeting_url).encode()).digest()


class TransportProbe:
    """Keep one controlled transport test active per server process."""

    def __init__(self, transport: MeetingTransport, public_url: str, store: "MeetingStore | None" = None,
                 bus: EventBus | None = None):
        self.transport = transport
        self.public_url = public_url
        self.store = store
        self.bus = bus or EventBus()
        self.aliases: Callable[[], tuple[str, ...]] = tuple
        self.sessions: dict[UUID, Session] = {}

    @property
    def active(self) -> Session | None:
        return next((item for item in self.sessions.values() if not item.status.terminal), None)

    async def restore(self):
        if self.store is None:
            return
        active = await self.store.active()
        if active:
            session = await self.get(active["id"], remember=True)
            if session and session.status == Status.STARTING:
                session.status = Status.JOIN_UNCONFIRMED
                session.reason = "provider_join_unconfirmed"
                await self.store.save(session)

    async def get(self, session_id: UUID, *, remember: bool = False) -> Session | None:
        session = self.sessions.get(session_id)
        if session or self.store is None:
            return session
        session = await self.store.load(session_id)
        if session and remember:
            return self.sessions.setdefault(session_id, session)
        return session

    def announce(self, session: Session) -> None:
        if session.status != session.announced:
            session.announced = session.status
            self.bus.publish("meeting.lifecycle", session.id, status=session.status.value, reason=session.reason)

    async def start(
        self, session_id: UUID, meeting_url: str, platform: Platform, name: str,
        knowledge_id: UUID | None = None, started_by: str | None = None,
    ) -> Session:
        url_digest = digest(meeting_url)
        existing = await self.get(session_id) or self.sessions.get(session_id)
        if existing is not None:
            if existing.url_digest != url_digest or existing.name != name or existing.knowledge_id != knowledge_id:
                raise ActiveSessionError("This session ID belongs to another request")
            return existing
        if self.active:
            raise ActiveSessionError("Stop the active transport test before starting another")
        if len(self.sessions) >= 8:
            del self.sessions[next(iter(self.sessions))]

        session = Session(session_id, platform, name, url_digest, knowledge_id=knowledge_id, started_by=started_by)
        self.sessions[session_id] = session
        if self.store:
            try:
                reserved = await self.store.reserve(session)
            except Exception:
                self.sessions.pop(session_id, None)
                raise
            if not reserved:
                self.sessions.pop(session_id, None)
                raise ActiveSessionError("Stop the active meeting before starting another")
        spec = BotSpec(
            session_id=session_id,
            meeting_url=meeting_url,
            platform=platform,
            name=name,
            transcript_url=f"{self.public_url}/transport/recall/transcript",
            agent_url=f"{self.public_url}/transport/agent/{session_id}#{session.agent_token}",
        )
        try:
            bot_id = await self.transport.join(spec)
        except TransportError as error:
            async with session.lock:
                if session.status == Status.STARTING:
                    session.status = Status.JOIN_UNCONFIRMED if error.uncertain else Status.FAILED
                    session.reason = "provider_join_unconfirmed" if error.uncertain else "provider_join_rejected"
                    if self.store:
                        await self.store.save(session)
        else:
            async with session.lock:
                if session.bot_id is None:
                    session.bot_id = bot_id
                if session.status == Status.STARTING:
                    session.status = Status.JOINING
                if self.store:
                    await self.store.save(session)
        self.announce(session)
        return session

    async def stop(self, session: Session) -> None:
        async with session.lock:
            if session.status.terminal or session.leave_in_progress or session.leave_accepted:
                return
            if session.bot_id is None:
                raise ActiveSessionError("The provider has yet to confirm the bot ID")
            previous_status = session.status
            previous_updated_at = session.updated_at
            if self.store:
                await self.store.save(replace(session, status=Status.STOPPING, leave_requested=True))
            session.leave_in_progress = True
            session.leave_requested = True
            session.status = Status.STOPPING
        try:
            await self.transport.leave(session.bot_id)
        except TransportError as error:
            async with session.lock:
                if error.uncertain or session.status.terminal:
                    return
                if previous_status != Status.STOPPING and session.updated_at == previous_updated_at:
                    session.leave_requested = False
                    session.status = previous_status
                    if self.store:
                        await self.store.save(session)
                raise
        else:
            async with session.lock:
                session.leave_accepted = True
                if self.store:
                    await self.store.save(session)
        finally:
            session.leave_in_progress = False
            self.announce(session)

    async def recover(self, session: Session) -> Session | None:
        if session.status.terminal:
            return session
        event = await self.transport.recover(session.id, session.bot_id)
        if event is None:
            return None
        return await self.receive(event) or session

    async def release_join(self, session: Session) -> bool:
        if not session.can_release_join:
            return False
        if await self.recover(session) is not None:
            return False
        async with session.lock:
            # A provider callback may have established the bot during lookup.
            if not session.can_release_join:
                return False
            failed = replace(session, status=Status.FAILED, reason="join_released_by_operator")
            if self.store:
                await self.store.save(failed)
            session.status, session.reason = failed.status, failed.reason
            self.announce(session)
            return True

    async def receive(self, event: MeetingEvent) -> Session | None:
        session = await self.get(event.session_id, remember=True) if event.session_id else None
        if session is None:
            session = next((item for item in self.sessions.values() if item.bot_id == event.bot_id), None)
        if session is None and self.store:
            row = await self.store.find_by_bot(event.bot_id)
            session = await self.get(row["id"], remember=True) if row else None
        if session is None:
            return None
        async with session.lock:
            if session.bot_id not in (None, event.bot_id) or event.delivery_id in session.deliveries:
                return None
            received_at = datetime.now(timezone.utc)
            session.aliases = self.aliases()
            question = session.detect_question(event.content) if isinstance(event.content, Utterance) else None
            if self.store:
                next_state = replace(
                    session, bot_id=event.bot_id, utterances=deque(session.utterances, maxlen=300),
                    deliveries=deque(session.deliveries, maxlen=2048),
                    clip=replace(session.clip) if session.clip else None,
                )
                next_state.apply(event, received_at, question)
                finished = next_state.status.terminal and not session.status.terminal
                if not await self.store.record(
                    event, next_state, finished=finished, question=question, received_at=received_at,
                ):
                    return None
            session.apply(event, received_at, question)
            session.bot_id = event.bot_id
            if isinstance(event.content, Utterance):
                said = event.content
                self.bus.publish("transcript.utterance", session.id, speaker_id=said.speaker_id, speaker=said.speaker,
                                 text=said.text, start_seconds=said.start_seconds)
            else:
                self.announce(session)
            return session
