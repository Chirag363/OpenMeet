import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from uuid import UUID

from openmeet_api.features.meetings.session import Clip, Session
from openmeet_api.harness import (
    LOGGED, OPEN, AgentFailure, Event, EventBus, Handover, MeetingAgent, Question, Reply, Turn, TurnStatus, citation,
    without_citations,
)
from openmeet_api.transports.base import Status


Speak = Callable[[str], Awaitable[bytes]]
SaveAnswer = Callable[[Session, str, str, str, list], Awaitable[None]]
FinishQuestion = Callable[[Session, str, str], Awaitable[None]]
AddTurn = Callable[[UUID, Turn], Awaitable[Turn | None]]
SaveTurn = Callable[[Turn], Awaitable[None]]
SaveHandover = Callable[[UUID, Handover | None], Awaitable[None]]
QUESTION_LIFETIME = timedelta(seconds=90)
GREETING_PAUSE = timedelta(seconds=1.5)  # "Hey OpenMeet" is often followed by the question.
ANSWER_SECONDS = 45
QUEUE_LIFETIME = timedelta(seconds=60)
APPROVAL_LIFETIME = timedelta(minutes=5)
TURN_PAUSE = 1.5  # Seconds of quiet before an agent speaks without being asked.
OFFER_PAUSE = 4  # Longer, because nobody is waiting for it.
# Said instead of an answer the operator has to see first. It must not hint at what was found.
HELD: dict[TurnStatus, str] = {
    "awaiting_approval": "I need approval before I can share that. I've asked for it.",
    "private": "I can't answer that out loud. I've passed it on privately.",
}
logger = logging.getLogger("openmeet.floor")


def log_event(event: Event) -> None:
    """One JSON line per step, linked by question ID. Never what was said."""
    if event.type != "transcript.utterance":
        fields = {key: value for key, value in event.data.items() if key in LOGGED}
        logger.info(json.dumps({"event": event.type, "meeting": event.meeting_id and str(event.meeting_id), **fields}))


class Floor:
    """Decides when an agent speaks. Takes questions to the agent, and turns its replies into audio."""

    def __init__(
        self, agent: MeetingAgent, speak: Speak, bus: EventBus, *,
        save_answer: SaveAnswer | None = None, finish_question: FinishQuestion | None = None,
        add_turn: AddTurn | None = None, save_turn: SaveTurn | None = None,
        save_handover: SaveHandover | None = None,
    ):
        self.agent = agent
        self.speak = speak
        self.bus = bus
        self.save_answer = save_answer
        self.finish_question = finish_question
        self.add_turn = add_turn
        self.save_turn = save_turn
        self.save_handover = save_handover
        self.tasks: dict[UUID, asyncio.Task[None]] = {}
        self._saves: set[asyncio.Task[None]] = set()
        self._saving = asyncio.Lock()

    def agent_for(self, session: Session) -> MeetingAgent:
        """Whoever was called by name. Otherwise the agent that sent the bot, or OpenMeet's own assistant."""
        agents = {key: agent for key, agent in session.agents.items() if agent.available()}
        if session.standing_in and session.handover:
            return agents.get(session.handover.agent_id) or self.agent
        chosen = agents.get(session.addressee or "") or agents.get(session.started_by or "")
        if chosen or not agents or self.agent.available():
            return chosen or self.agent
        return next(iter(agents.values()))

    def update(self, session: Session) -> None:
        """Start on the pending question, or else the next turn in the queue. Safe to call often."""
        self._expire(session)
        if session.status != Status.LISTENING:
            self.cancel(session)
            return
        if session.id not in self.tasks and not self._start_question(session):
            self._start_turn(session)

    def _start_question(self, session: Session) -> bool:
        """True if a question has the floor, even if it is still waiting for something."""
        question_id = session.question_delivery_id
        if not session.latest_question or question_id is None:
            return False
        age = datetime.now(timezone.utc) - (session.question_received_at or datetime.min.replace(tzinfo=timezone.utc))
        if question_id == session.greeting_id and age < GREETING_PAUSE:
            return True  # The bot's page polls twice a second, which brings us back here.
        if session.question_received_at and age >= QUESTION_LIFETIME:
            self._start_task(session, self._finish_pending(session, question_id, "interrupted"))
            return True
        agent = self.agent_for(session)
        if not agent.available() or question_id == session.attempted_question_id:
            return False
        if session.clip and session.clip.status == "queued" and session.clip.turn and session.clip.turn.kind == "offer":
            self.withdraw_offers(session)  # Someone wants an answer, so the offer gives way.
        if session.clip and session.clip.active:
            return True

        session.attempted_question_id = question_id
        stand_in = session.handover if session.standing_in else None
        question = Question(
            question_id, session.latest_question,
            transcript=tuple(sorted(session.utterances, key=lambda item: item.start_seconds)),
            previous_answer=session.answer, knowledge_id=session.knowledge_id, meeting_id=session.id,
            helpers={} if stand_in else {
                item.id: item.name for item in session.agents.values() if item is not agent and item.takes_tasks},
            stand_in=stand_in,
            asked_by=next((item.speaker or "" for item in reversed(session.utterances)
                           if item.start_seconds == session.latest_question_start), ""),
        )
        session.answer_question = session.latest_question
        session.answer = None
        session.answer_sources = []
        session.answer_status = "thinking"
        session.clip = None
        self.bus.publish("agent.addressed", session.id, question_id=question_id, agent=agent.id, text=question.text)
        self._start_task(session, self._run_reply(session, agent, question))
        return True

    def _start_turn(self, session: Session) -> None:
        if session.clip and session.clip.active:
            return
        queued = sorted((turn for turn in session.turns if turn.status == "queued"), key=lambda turn: turn.kind == "offer")
        if queued and not _talking(session, OFFER_PAUSE if queued[0].kind == "offer" else TURN_PAUSE):
            self._start_task(session, self._run_turn(session, queued[0]))

    async def request(self, session: Session, turn: Turn) -> Turn:
        """Record what an agent wants to say. Returns the earlier turn if this is a retry."""
        earlier = await self.add_turn(session.id, turn) if self.add_turn else next(
            (item for item in session.turns if turn.key and (item.agent_id, item.key) == (turn.agent_id, turn.key)), None)
        if earlier:
            return next((item for item in session.turns if item.id == earlier.id), earlier)
        session.turns.append(turn)
        self._announce(session, turn)
        return turn

    async def say(self, session: Session, text: str) -> None:
        """OpenMeet's own news, at the next pause."""
        await self.request(session, Turn(
            "openmeet", "OpenMeet", "", text, "queued", datetime.now(timezone.utc) + QUEUE_LIFETIME))
        self.update(session)

    async def hand_over(self, session: Session, handover: Handover | None) -> None:
        """Let an agent answer for someone who steps out, or stop that. Everyone in the call is told."""
        before = session.handover
        if self.save_handover:
            await self.save_handover(session.id, handover)
        session.handover, session.standing_in = handover, False
        if session.status != Status.LISTENING or not (before or handover):
            return
        if handover:
            agent = session.agents.get(handover.agent_id)
            await self.say(session, f"{handover.person} has stepped out. {agent.name if agent else session.name} "
                                    "can answer some questions for them.")
        else:
            await self.say(session, f"I've stopped answering for {before.person}.")

    def withdraw_offers(self, session: Session) -> None:
        for turn in session.turns:
            if turn.kind == "offer" and turn.status in ("queued", "speaking"):
                self.set_turn(session, turn, "cancelled")
        if session.clip and session.clip.active and session.clip.turn and session.clip.turn.kind == "offer":
            self._drop_clip(session, "cancelled")

    async def answer_offer(self, session: Session, accepted: bool) -> None:
        """Anyone may turn an offer down. Taking it up needs the operator, because a voice proves nothing."""
        offer = session.offer
        self.withdraw_offers(session)
        if accepted and any(turn.kind == "note" and turn.title == offer.title and turn.status == "noted"
                            for turn in session.turns):
            await self.say(session, "That needs approval in the console first.")

    def show_work(self, session: Session, turn: Turn) -> None:
        self.take_down(session)
        self.set_turn(session, turn, "on_screen")

    def take_down(self, session: Session) -> None:
        for turn in session.turns:
            if turn.status == "on_screen":
                self.set_turn(session, turn, "taken_down")

    def release(self, session: Session, turn: Turn) -> None:
        """The operator approved it."""
        if turn.kind == "note":
            self.withdraw_offers(session)
        turn.expires_at = datetime.now(timezone.utc) + QUEUE_LIFETIME
        self.set_turn(session, turn, "queued")
        self.update(session)

    def set_turn(self, session: Session, turn: Turn | None, status: TurnStatus) -> None:
        if turn is None or turn.status == status:
            return
        turn.status = status
        self._announce(session, turn)
        if self.save_turn:
            task = asyncio.create_task(self._save_turn(turn))
            self._saves.add(task)
            task.add_done_callback(self._saves.discard)

    def _announce(self, session: Session, turn: Turn) -> None:
        self.bus.publish("turn.updated", session.id, turn_id=str(turn.id), agent=turn.agent_id, status=turn.status)

    async def _save_turn(self, turn: Turn) -> None:
        async with self._saving:  # One at a time, so an older status cannot land last.
            try:
                await self.save_turn(turn)
            except Exception as error:
                logger.warning("Turn save failed (%s)", type(error).__name__)

    def drop_turns(self, session: Session, statuses: set[TurnStatus] = OPEN, *, agent_id: str | None = None) -> None:
        for turn in session.turns:
            if turn.status in statuses and agent_id in (None, turn.agent_id):
                self.set_turn(session, turn, "cancelled")

    def _start_task(self, session: Session, operation) -> None:
        task = asyncio.create_task(operation)
        self.tasks[session.id] = task
        task.add_done_callback(lambda _: self.tasks.pop(session.id, None))

    def cancel(self, session: Session) -> None:
        """The meeting stopped listening. Audio that is already playing is left to finish."""
        task = self.tasks.get(session.id)
        if task is not None and not task.done():
            if session.answer_status != "interrupted":
                session.answer_status = "cancelled"
            session.attempted_question_id = None
            task.cancel()
        if session.clip and session.clip.status == "queued":
            self._drop_clip(session, "cancelled")
        playing = session.clip.turn if session.clip and session.clip.active else None
        for turn in session.turns:
            if turn.status == "speaking" and turn is not playing:
                self.set_turn(session, turn, "cancelled")
        if session.status.terminal:
            self.drop_turns(session)
            self.take_down(session)

    async def stop(self, session: Session) -> None:
        """Someone asked the bot to stop: drop the answer in progress and any audio, including what is playing."""
        question_id = session.question_delivery_id
        self.cancel(session)
        if session.clip and session.clip.active:
            self._drop_clip(session, "cancelled")
        elif question_id:
            self.bus.publish("speech.cancelled", session.id, question_id=question_id, reason="cancelled")
        if question_id:
            await self._finish_pending(session, question_id, "interrupted")
        self.drop_turns(session, {"queued", "speaking"})
        session.answer_status = "stopped"

    async def shutdown(self) -> None:
        tasks = tuple(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, *self._saves, return_exceptions=True)

    def next_clip(self, session: Session) -> Clip | None:
        """Hand queued audio to the bot's page, once."""
        self._expire(session)
        waiting = session.clip
        if waiting and waiting.status == "queued" and waiting.turn and not waiting.question_id and _talking(session, TURN_PAUSE):
            session.last_agent_poll = time.monotonic()
            return None  # Someone started talking while the audio was made, and nobody asked for it.
        clip = session.take_clip()
        if clip:
            self.bus.publish("speech.started", session.id, question_id=clip.question_id)
        return clip

    def finish_clip(self, session: Session, clip_id: UUID, played: bool) -> None:
        clip = session.clip
        if clip and clip.id == clip_id and clip.status == "delivered":
            clip.status = "played" if played else "failed"
            self.set_turn(session, clip.turn, "spoken" if played else "failed")
            self.bus.publish("speech.completed", session.id, question_id=clip.question_id, played=played)

    def _expire(self, session: Session) -> None:
        if session.clip and session.clip.active and session.clip.overdue:
            self._drop_clip(session, "expired")
        now = datetime.now(timezone.utc)
        for turn in session.turns:
            if turn.status in ("queued", "awaiting_approval") and now >= turn.expires_at:
                self.set_turn(session, turn, "expired")

    def _drop_clip(self, session: Session, reason: str) -> None:
        clip = session.clip
        clip.data, clip.status = b"", reason
        self.set_turn(session, clip.turn, reason)
        self.bus.publish("speech.cancelled", session.id, question_id=clip.question_id, reason=reason)

    async def _finish_pending(self, session: Session, question_id: str, state: str) -> None:
        async with session.lock:
            if session.question_delivery_id != question_id or session.status != Status.LISTENING:
                return
            if self.finish_question:
                try:
                    await self.finish_question(session, question_id, state)
                except Exception as error:
                    logger.warning("Question state save failed (%s)", type(error).__name__)
                    return
            session.question_delivery_id = None
            session.question_received_at = None
            if state == "interrupted":
                session.answer_status = "interrupted"

    async def _run_reply(self, session: Session, agent: MeetingAgent, question: Question) -> None:
        start, heard, turn = time.monotonic(), session.question_received_at, None
        try:
            async with asyncio.timeout(ANSWER_SECONDS):
                reply = await agent.answer(question)
            if reply.pass_to:
                if (helper := session.agents.get(reply.pass_to)) is None:
                    raise AgentFailure("agent_left")
                agent = helper
                self.bus.publish(
                    "agent.addressed", session.id, question_id=question.id, agent=agent.id, text=question.text)
                async with asyncio.timeout(ANSWER_SECONDS):
                    reply = await agent.answer(replace(question, helpers={}))
            turn = reply.turn
            if not without_citations(reply.text):
                raise AgentFailure
            stand_in = question.stand_in
            if turn is None and (reply.private or stand_in):
                held = reply.private or stand_in.approve
                turn = await self.request(session, Turn(
                    agent.id, agent.name, stand_in.person if stand_in else agent.owner, reply.text,
                    "awaiting_approval" if held else "queued",
                    datetime.now(timezone.utc) + APPROVAL_LIFETIME, reply.sources, question.text))
            if turn and turn.status != "queued":
                reply, turn = Reply(HELD[turn.status]), None
            await self._accept(session, question, reply, self._byline(session, turn))
        except Exception as error:
            reason = error.reason if isinstance(error, AgentFailure) else "answer_failed"
            logger.warning("No answer from %s (%s)", agent.id, type(error.__cause__ or error).__name__)
            session.answer_status = reason
            self.set_turn(session, turn, "failed")
            self.bus.publish("agent.failed", session.id, question_id=question.id, agent=agent.id, reason=reason)
            await self._finish_pending(session, question.id, "failed")
            return
        if session.answer_status != "preparing_audio":
            self.set_turn(session, turn, "cancelled")
            return  # The meeting or the question ended while the agent was answering.
        self.set_turn(session, turn, "speaking")
        await self._say(session, agent.id, turn, question.id, heard, start)

    async def _run_turn(self, session: Session, turn: Turn) -> None:
        """Say something nobody asked for just now: an agent's own update, or an answer the operator released."""
        self.set_turn(session, turn, "speaking")
        session.latest_question = session.answer_question = turn.question
        session.answer_ms = session.clip = None
        self._show(session, Reply(turn.text, turn.sources), self._byline(session, turn))
        await self._say(session, turn.agent_id, turn, None, None, time.monotonic())

    async def _say(self, session: Session, agent_id: str, turn: Turn | None, question_id: str | None,
                   heard: datetime | None, start: float) -> None:
        """Speak what is now on screen."""
        ids = {"question_id": question_id, "turn_id": str(turn.id) if turn else None}
        spoken = without_citations(session.answer)
        if session.answer_by:
            spoken = f"{session.answer_by}. {spoken}"
        answered = time.monotonic()
        self.bus.publish("speech.requested", session.id, **ids, agent=agent_id, text=spoken,
                         sources=session.answer_sources, answer_ms=round((answered - start) * 1000))
        try:
            audio = await self.speak(spoken)
        except Exception as error:
            logger.warning("Voice generation failed (%s)", type(error).__name__)
            session.answer_status = "audio_failed"
            self.set_turn(session, turn, "shown")
            self.bus.publish("speech.failed", session.id, **ids)
            return
        if session.status != Status.LISTENING or (turn and turn.status == "cancelled"):
            session.answer_status = "cancelled"
            self.set_turn(session, turn, "cancelled")
            return
        session.clip = Clip(audio, media_type="audio/wav", question_id=question_id, turn=turn)
        session.answer_status = "ready"
        session.answer_ms = round((datetime.now(timezone.utc) - heard).total_seconds() * 1000) if heard else None
        self.bus.publish("speech.ready", session.id, **ids,
                         voice_ms=round((time.monotonic() - answered) * 1000), total_ms=session.answer_ms)

    @staticmethod
    def _byline(session: Session, turn: Turn | None) -> str:
        """People hear one voice, so say whose words these are. The bot does not need to introduce itself."""
        if turn is None:
            return ""
        if turn.owner:
            return f"{turn.agent}, for {turn.owner}"
        return "" if turn.agent_id == "openmeet" or turn.agent.casefold() == session.name.casefold() else turn.agent

    @staticmethod
    def _show(session: Session, reply: Reply, byline: str) -> None:
        session.answer = _cited(reply)
        session.answer_sources = [asdict(source) for source in reply.sources]
        session.answer_by = byline
        session.answer_status = "preparing_audio"

    async def _accept(self, session: Session, question: Question, reply: Reply, byline: str) -> None:
        """Save the reply and show it. After this the question counts as answered."""
        async with session.lock:
            if session.status != Status.LISTENING:
                session.answer_status = "cancelled"
                return
            if session.question_delivery_id != question.id:
                return
            if self.save_answer:
                try:
                    await self.save_answer(session, question.id, question.text, _cited(reply),
                                           [asdict(source) for source in reply.sources])
                except Exception as error:
                    raise AgentFailure("answer_save_failed") from error
            session.question_delivery_id = None
            session.question_received_at = None
            self._show(session, reply, byline)


def _talking(session: Session, pause: float) -> bool:
    return session.heard_at is not None and time.monotonic() - session.heard_at < pause


def _cited(reply: Reply) -> str:
    """The text without markers for sources that are not there."""
    known = {source.id for source in reply.sources}
    return citation.sub(lambda match: match[0] if match[1] in known else "", reply.text).strip()
