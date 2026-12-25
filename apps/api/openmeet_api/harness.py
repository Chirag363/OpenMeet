"""The line between OpenMeet and the agents that take part in its meetings.

An agent decides what to say. OpenMeet does everything else: it works out who was asked, saves the exchange, speaks
the reply, stops when told to, and shows it on screen. The built-in assistant has no other way in, so anything it can
do in a meeting, an outside agent can be given too.
"""

import itertools
import logging
import re
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal, Protocol
from uuid import UUID, uuid4

from openmeet_api.transports.base import Utterance


logger = logging.getLogger("openmeet.events")

EventType = Literal[
    "meeting.lifecycle",     # status, reason
    "transcript.utterance",  # speaker_id, speaker, text, start_seconds
    "agent.addressed",       # question_id, agent, text
    "agent.failed",          # question_id, agent, reason
    "speech.requested",      # question_id, agent, text, sources, answer_ms
    "speech.ready",          # question_id, voice_ms, total_ms
    "speech.started",        # question_id
    "speech.completed",      # question_id, played
    "speech.cancelled",      # question_id, reason
    "speech.failed",         # question_id
    "turn.updated",          # turn_id, agent, status. Never the text, which may be private
    "action.updated",        # action_id, agent, status. The same applies
    "message.added",         # agent, from_operator. The same applies
    "task.updated",          # task_id, agent, status. The same applies
    "agent.attached",        # agent
    "agent.detached",        # agent
    "stage.updated",         # sharing
]
LOGGED = {"turn_id", "action_id", "task_id", "status", "reason", "agent", "question_id", "answer_ms", "voice_ms", "total_ms", "played", "sharing"}


@dataclass(frozen=True)
class Event:
    type: EventType
    meeting_id: UUID | None  # None for an action drafted outside a meeting.
    data: dict
    id: int  # Always increases, also across restarts.
    at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


HISTORY = 2000  # Events kept for a listener that reconnects.


class EventBus:
    """Tells every subscriber what happened, in order. Subscribers must return at once, so queue any real work."""

    def __init__(self):
        self._subscribers: list[Callable[[Event], None]] = []
        start = time.time_ns() // 1000
        self._ids = itertools.count(start)
        self._lost = start - 1  # The newest event that can no longer be replayed.
        self._history: deque[Event] = deque()

    def subscribe(self, receive: Callable[[Event], None]) -> Callable[[], None]:
        self._subscribers.append(receive)
        return lambda: self._subscribers.remove(receive)

    def publish(self, type: EventType, meeting_id: UUID | None, **data) -> None:
        event = Event(type, meeting_id, data, next(self._ids))
        self._history.append(event)
        if len(self._history) > HISTORY:
            self._lost = self._history.popleft().id
        for receive in tuple(self._subscribers):
            try:
                receive(event)
            except Exception:
                logger.exception("An event subscriber failed (%s)", type)


    def since(self, last_id: int) -> tuple[bool, list[Event]]:
        """Events after `last_id`, and whether that is all of them."""
        return last_id >= self._lost, [event for event in self._history if event.id > last_id]


@dataclass(frozen=True)
class Handover:
    """Someone stepped out, and an agent answers questions put to them."""

    agent_id: str
    person: str
    brief: str  # All the agent may say for them.
    approve: bool  # The operator releases each answer.


@dataclass(frozen=True)
class Question:
    """Something a participant asked an agent, with what it needs to answer."""

    id: str
    text: str
    transcript: tuple[Utterance, ...] = ()
    previous_answer: str | None = None
    knowledge_id: UUID | None = None
    meeting_id: UUID | None = None
    helpers: Mapping[str, str] = field(default_factory=dict)  # Agents that take on work: their ID and name.
    stand_in: Handover | None = None  # Set when the question was for someone who stepped out.
    asked_by: str = ""  # The name in the call, which proves nothing.


@dataclass(frozen=True)
class Source:
    id: str
    filename: str
    page: int | None = None


TurnStatus = Literal[
    "awaiting_approval",  # Only the operator can see it. They can release it into the call.
    "private",            # Only the operator can see it, and it stays that way.
    "noted",              # A note for the operator, who can have it read out until the meeting ends.
    "queued", "speaking",
    "spoken", "shown",    # `shown` means the voice failed, so it was only on screen.
    "on_screen", "taken_down",
    "rejected", "cancelled", "expired", "failed",
]
TurnKind = Literal[
    "say",
    "note",   # Something OpenMeet found that fits the conversation.
    "offer",  # Says aloud that there is a note, and nothing about it.
    "work",   # Something finished, to show on the shared screen.
]
OPEN: set[TurnStatus] = {"awaiting_approval", "queued", "speaking"}


@dataclass
class Turn:
    """One thing an agent wants to say, from asking until it has been heard or dropped."""

    agent_id: str
    agent: str
    owner: str
    text: str
    status: TurnStatus
    expires_at: datetime
    sources: tuple[Source, ...] = ()
    question: str | None = None
    key: str | None = None  # The agent's own name for this request, so a retry cannot speak twice.
    kind: TurnKind = "say"
    title: str = ""  # The topic of a note, or the heading of finished work.
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class Reply:
    """`text` may cite a source as [S1]. OpenMeet removes the markers before the reply is spoken or shown."""

    text: str
    sources: tuple[Source, ...] = ()
    private: bool = False  # Drawn from something only the owner may see, so they must release it first.
    turn: Turn | None = None  # Set for outside agents, whose words are recorded and may need approval.
    pass_to: str | None = None  # Let this helper answer instead.


class AgentFailure(Exception):
    def __init__(self, reason: str = "answer_failed"):
        super().__init__(reason)
        self.reason = reason


class MeetingAgent(Protocol):
    id: str
    name: str
    owner: str  # Whom it speaks for. Blank for OpenMeet itself.

    def available(self) -> bool:
        """False leaves a question waiting, for example until a key has been added."""

    async def answer(self, question: Question) -> Reply:
        """Cancelled if someone says stop or the meeting ends. Raise AgentFailure to give a reason."""


citation = re.compile(r"\[(S[1-9][0-9]*)\]")


def without_citations(text: str) -> str:
    return citation.sub("", text).strip()


markdown = [
    (re.compile(r"!?\[([^\]]+)\]\([^()\s]+\)"), r"\1"),  # Links and images
    (re.compile(r"^[ \t]*(?:#{1,6}|[-*+>])[ \t]+", re.MULTILINE), ""),  # Headings, bullets, and quotes
    (re.compile(r"(?<!\w)(\*{1,3}|_{1,3}|`{1,3})(?=\S)(.+?)(?<=\S)\1(?!\w)", re.DOTALL), r"\2"),  # Emphasis and code
]


def plain(text: str) -> str:
    """Agents write Markdown out of habit, and people in the call would hear and see its symbols."""
    for pattern, kept in markdown:
        text = pattern.sub(kept, text)
    return text.strip()
