import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from uuid import UUID

from openmeet_api.core.ai import AI
from openmeet_api.features.agent.answer import AnswerInput
from openmeet_api.features.meetings.session import Clip, Session, source_marker
from openmeet_api.transports.base import Status


Answer = Callable[[AI, AnswerInput], Awaitable[str]]
Speak = Callable[[AI, str], Awaitable[bytes]]
Retrieve = Callable[[AI, UUID, str], Awaitable[list[dict]]]
SaveAnswer = Callable[[Session, str, str, str, list], Awaitable[None]]
FinishQuestion = Callable[[Session, str, str], Awaitable[None]]
QUESTION_LIFETIME = timedelta(seconds=90)
GREETING_PAUSE = timedelta(seconds=1.5)  # "Hey OpenMeet" is often followed by the question.
logger = logging.getLogger("openmeet.replies")


def trace(event: str, session: Session, question_id: str | None, **fields) -> None:
    """One JSON line per step. The question ID links the caption, the answer, and its playback. No speech content."""
    logger.info(json.dumps({"event": event, "meeting": str(session.id), "question": question_id, **fields}))


class LiveReplies:
    def __init__(
        self, answer: Answer, speak: Speak, *, retrieve: Retrieve | None = None,
        save_answer: SaveAnswer | None = None,
        finish_question: FinishQuestion | None = None,
    ):
        self.answer = answer
        self.speak = speak
        self.retrieve = retrieve
        self.save_answer = save_answer
        self.finish_question = finish_question
        self.tasks: dict[UUID, asyncio.Task[None]] = {}

    def update(self, session: Session, ai: AI | None) -> None:
        if session.status != Status.LISTENING:
            self.cancel(session)
            return
        question_id = session.question_delivery_id
        if not session.latest_question or question_id is None or session.id in self.tasks:
            return
        age = datetime.now(timezone.utc) - (session.question_received_at or datetime.min.replace(tzinfo=timezone.utc))
        if question_id == session.greeting_id and age < GREETING_PAUSE:
            return  # The bot's page polls twice a second, which brings us back here.
        if session.question_received_at and age >= QUESTION_LIFETIME:
            self._start_task(session, self._finish_pending(session, question_id, "interrupted"))
            return
        if ai is None or question_id == session.attempted_question_id:
            return
        if session.clip:
            session.clip.expire()
            if session.clip.status in ("queued", "delivered"):
                return

        session.attempted_question_id = question_id
        transcript = sorted(session.utterances, key=lambda item: item.start_seconds)
        evidence: AnswerInput = {
            "question": session.latest_question,
            "transcript": transcript,
            "previous_answer": session.answer,
        }
        session.answer_question = session.latest_question
        session.answer = None
        session.answer_sources = []
        session.answer_status = "thinking"
        session.clip = None
        self._start_task(session, self._run_reply(session, ai, evidence, question_id))

    def _start_task(self, session: Session, operation) -> None:
        task = asyncio.create_task(operation)
        self.tasks[session.id] = task
        task.add_done_callback(lambda _: self.tasks.pop(session.id, None))

    def cancel(self, session: Session) -> None:
        task = self.tasks.get(session.id)
        if task is not None and not task.done():
            if session.answer_status != "interrupted":
                session.answer_status = "cancelled"
            session.attempted_question_id = None
            task.cancel()

    async def stop(self, session: Session) -> None:
        """Someone asked the bot to stop: drop the answer in progress and any audio, including what is playing."""
        question_id = session.question_delivery_id
        self.cancel(session)
        if session.clip and session.clip.status in ("queued", "delivered"):
            session.clip.data = b""
            session.clip.status = "cancelled"
        if question_id:
            await self._finish_pending(session, question_id, "interrupted")
        session.answer_status = "stopped"
        trace("stopped", session, question_id)

    async def shutdown(self) -> None:
        tasks = tuple(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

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

    async def _run_reply(self, session: Session, ai: AI, evidence: AnswerInput, question_id: str) -> None:
        await self._reply(session, ai, evidence, question_id)
        if session.answer_status in ("retrieval_failed", "answer_failed", "answer_save_failed"):
            await self._finish_pending(session, question_id, "failed")

    async def _reply(self, session: Session, ai: AI, evidence: AnswerInput, question_id: str) -> None:
        start = time.monotonic()
        heard = session.question_received_at
        sources = []
        if session.knowledge_id:
            if self.retrieve:
                try:
                    sources = await self.retrieve(ai, session.knowledge_id, evidence["question"])
                except Exception as error:
                    logger.warning("Knowledge retrieval failed (%s)", type(error).__name__)
                    session.answer_status = "retrieval_failed"
                    return
            if not sources:
                # A previous answer may cite documents that are no longer available for this call.
                evidence["previous_answer"] = None
        evidence["sources"] = [
            {"id": f"S{index}", "filename": item["filename"], "page": item["page"], "text": item["text"]}
            for index, item in enumerate(sources, 1)
        ]
        try:
            text = await self.answer(ai, evidence)
        except Exception as error:
            logger.warning("Answer generation failed (%s)", type(error).__name__)
            session.answer_status = "answer_failed"
            return
        if session.status != Status.LISTENING:
            session.answer_status = "cancelled"
            return
        source_ids = {match.group(1) for match in source_marker.finditer(text)}
        citations = [
            {"id": item["id"], "filename": item["filename"], "page": item["page"]}
            for index, item in enumerate(evidence["sources"], 1) if str(index) in source_ids
        ]
        citations += [{"id": name, "filename": name, "page": None} for name in evidence.get("used", [])]
        spoken = source_marker.sub("", text).strip()
        if not spoken:
            session.answer_status = "answer_failed"
            return
        valid_labels = {item["id"] for item in citations}
        text = source_marker.sub(lambda match: match[0] if f"S{match[1]}" in valid_labels else "", text).strip()
        async with session.lock:
            if session.status != Status.LISTENING or session.question_delivery_id != question_id:
                return
            if self.save_answer:
                try:
                    await self.save_answer(session, question_id, evidence["question"], text, citations)
                except Exception as error:
                    logger.warning("Answer save failed (%s)", type(error).__name__)
                    session.answer_status = "answer_save_failed"
                    return
            session.question_delivery_id = None
            session.question_received_at = None
            session.answer = text
            session.answer_sources = citations
            session.answer_status = "preparing_audio"
        text_ms = round((time.monotonic() - start) * 1000)
        try:
            audio = await self.speak(ai, spoken)
        except Exception as error:
            logger.warning("Voice generation failed (%s)", type(error).__name__)
            session.answer_status = "audio_failed"
            return
        if session.status != Status.LISTENING:
            session.answer_status = "cancelled"
            return
        session.clip = Clip(audio, media_type="audio/wav", question_id=question_id)
        session.answer_status = "ready"
        voice_ms = round((time.monotonic() - start) * 1000) - text_ms
        session.answer_ms = round((datetime.now(timezone.utc) - heard).total_seconds() * 1000) if heard else None
        trace("answered", session, question_id, provider=getattr(getattr(ai, "chat", None), "provider", None),
              text_ms=text_ms, voice_ms=voice_ms, total_ms=session.answer_ms)
