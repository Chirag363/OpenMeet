from collections import deque
from uuid import UUID

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from app.meetings.contracts import MeetingEvent, Platform, Status, Utterance
from .jobs import enqueue


class MeetingStore:
    def __init__(self, db):
        self.db = db

    async def reserve(self, session) -> bool:
        async with self.db.transaction() as conn:
            try:
                await conn.execute(
                    """INSERT INTO meetings (id, platform, name, url_digest, agent_token_digest, status, knowledge_id)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (session.id, session.platform.value, session.name, session.url_digest,
                     session.agent_token_digest, session.status.value, session.knowledge_id),
                )
            except UniqueViolation:
                await conn.rollback()
                return False
            return True

    async def rows(self):
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                """SELECT id, platform, name, status, created_at FROM meetings
                   ORDER BY (status NOT IN ('ended', 'failed')) DESC, created_at DESC LIMIT 200"""
            )).fetchall()

    async def active(self):
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                "SELECT id FROM meetings WHERE status NOT IN ('ended', 'failed') LIMIT 1"
            )).fetchone()

    async def find_by_bot(self, bot_id: UUID):
        async with self.db.transaction() as conn:
            return await (await conn.execute("SELECT id FROM meetings WHERE provider_id = %s", (bot_id,))).fetchone()

    async def load(self, meeting_id: UUID):
        from app.meetings.probe import Session

        async with self.db.transaction() as conn:
            row = await (await conn.execute("SELECT * FROM meetings WHERE id = %s", (meeting_id,))).fetchone()
            if row is None:
                return None
            transcript = await (await conn.execute(
                """SELECT speaker_id, speaker, text, start_seconds, end_seconds FROM utterances
                   WHERE meeting_id = %s ORDER BY start_seconds DESC, delivery_id DESC LIMIT 300""",
                (meeting_id,),
            )).fetchall()
            answer = await (await conn.execute(
                """SELECT question, answer, sources FROM answers
                   WHERE meeting_id = %s ORDER BY created_at DESC LIMIT 1""",
                (meeting_id,),
            )).fetchone()
        return Session(
            id=row["id"], platform=Platform(row["platform"]), name=row["name"],
            url_digest=row["url_digest"], agent_token="", agent_token_digest=row["agent_token_digest"],
            status=Status(row["status"]), bot_id=row["provider_id"], reason=row["reason"],
            updated_at=row["provider_updated_at"], leave_requested=row["leave_requested"],
            leave_accepted=row["leave_accepted"], knowledge_id=row["knowledge_id"],
            utterances=deque((Utterance(**item) for item in reversed(transcript)), maxlen=300),
            latest_question=answer["question"] if answer else None,
            answer_question=answer["question"] if answer else None,
            answer=answer["answer"] if answer else None,
            answer_sources=answer["sources"] if answer else [],
            answer_status="saved" if answer else None,
        )

    async def save(self, session):
        async with self.db.transaction() as conn:
            await self._write_state(conn, session)

    async def record(self, event: MeetingEvent, session, *, finished: bool) -> bool:
        async with self.db.transaction() as conn:
            result = await conn.execute(
                """INSERT INTO meeting_events (meeting_id, delivery_id) VALUES (%s, %s)
                   ON CONFLICT DO NOTHING""", (session.id, event.delivery_id),
            )
            if not result.rowcount:
                return False
            await self._write_state(conn, session)
            if isinstance(event.content, Utterance):
                utterance = event.content
                await conn.execute(
                    """INSERT INTO utterances (meeting_id, delivery_id, speaker_id, speaker, text, start_seconds, end_seconds)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (session.id, event.delivery_id, utterance.speaker_id, utterance.speaker, utterance.text,
                     utterance.start_seconds, utterance.end_seconds),
                )
            if session.status.terminal and (finished or isinstance(event.content, Utterance)):
                await self._queue_summary(conn, session.id)
            return True

    @staticmethod
    async def _write_state(conn, session):
        await conn.execute(
            """UPDATE meetings SET status = %s, provider_id = %s, reason = %s, provider_updated_at = %s,
                                   leave_requested = %s, leave_accepted = %s WHERE id = %s""",
            (session.status.value, session.bot_id, session.reason, session.updated_at,
             session.leave_requested, session.leave_accepted, session.id),
        )

    async def save_answer(self, session, event_id: str, question: str, answer: str, sources: list):
        async with self.db.transaction() as conn:
            await conn.execute(
                """INSERT INTO answers (meeting_id, delivery_id, question, answer, sources)
                   VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (session.id, event_id, question, answer, Jsonb(sources)),
            )

    async def archive(self, meeting_id: UUID):
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                """SELECT m.name, m.created_at, m.summary, j.state AS summary_status, j.error AS summary_error
                   FROM meetings m LEFT JOIN jobs j ON j.kind = 'summary' AND j.target_id = m.id
                   WHERE m.id = %s""", (meeting_id,),
            )).fetchone()

    async def transcript(self, meeting_id: UUID):
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                """SELECT speaker_id, speaker, text, start_seconds, end_seconds FROM utterances
                   WHERE meeting_id = %s ORDER BY start_seconds, delivery_id""", (meeting_id,),
            )).fetchall()

    async def retry_summary(self, meeting_id: UUID):
        async with self.db.transaction() as conn:
            meeting = await (await conn.execute(
                "SELECT status FROM meetings WHERE id = %s FOR UPDATE", (meeting_id,),
            )).fetchone()
            if not meeting or not Status(meeting["status"]).terminal:
                return False
            job = await (await conn.execute(
                "SELECT state FROM jobs WHERE kind = 'summary' AND target_id = %s", (meeting_id,),
            )).fetchone()
            if job and job["state"] in ("queued", "running"):
                return False
            return await self._queue_summary(conn, meeting_id)

    async def delete(self, meeting_id: UUID) -> bool:
        async with self.db.transaction() as conn:
            row = await (await conn.execute(
                "SELECT status FROM meetings WHERE id = %s FOR UPDATE", (meeting_id,),
            )).fetchone()
            if not row or not Status(row["status"]).terminal:
                return False
            await conn.execute("DELETE FROM jobs WHERE kind = 'summary' AND target_id = %s", (meeting_id,))
            await conn.execute("DELETE FROM meetings WHERE id = %s", (meeting_id,))
            return True

    @staticmethod
    async def _queue_summary(conn, meeting_id):
        row = await (await conn.execute("SELECT 1 FROM utterances WHERE meeting_id = %s LIMIT 1", (meeting_id,))).fetchone()
        if row is None:
            return False
        await enqueue(conn, "summary", meeting_id, delay=8)
        return True
