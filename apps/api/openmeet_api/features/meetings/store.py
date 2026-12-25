from collections import deque
from dataclasses import asdict
from datetime import datetime
from uuid import UUID

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from openmeet_api.features.knowledge.store import KnowledgeStore
from openmeet_api.features.meetings.session import ActiveSessionError, Session
from openmeet_api.gateway.agents import Profile, RemoteAgent
from openmeet_api.harness import OPEN, Handover, Source, Turn
from openmeet_api.jobs.queue import enqueue
from openmeet_api.transports.base import MeetingEvent, Platform, Status, Utterance


class MeetingStore:
    def __init__(self, db):
        self.db = db

    async def reserve(self, session) -> bool:
        async with self.db.transaction() as conn:
            if session.knowledge_id is not None:
                await conn.execute("SELECT id FROM knowledge_bases WHERE id = %s FOR SHARE", (session.knowledge_id,))
                if not await KnowledgeStore.has_indexed_documents(conn, session.knowledge_id, for_speech=True):
                    raise ActiveSessionError("Select a base approved for spoken answers with indexed documents")
            try:
                await conn.execute(
                    """INSERT INTO meetings (id, platform, name, url_digest, agent_token_digest, status, knowledge_id, created_at,
                                             started_by)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (session.id, session.platform.value, session.name, session.url_digest,
                     session.agent_token_digest, session.status.value, session.knowledge_id, session.created_at,
                     session.started_by),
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
            questions = await (await conn.execute(
                """SELECT DISTINCT ON (q.state = 'skipped_busy') q.delivery_id, q.question, q.state,
                          q.received_at, u.start_seconds
                   FROM meeting_questions q JOIN utterances u USING (meeting_id, delivery_id)
                   WHERE q.meeting_id = %s
                   ORDER BY (q.state = 'skipped_busy'), u.start_seconds DESC, q.received_at DESC""",
                (meeting_id,),
            )).fetchall()
            agents = await (await conn.execute(
                "SELECT a.* FROM meeting_agents m JOIN agents a ON a.id = m.agent_id WHERE m.meeting_id = %s",
                (meeting_id,),
            )).fetchall()
            turns = await (await conn.execute(
                """SELECT id, agent_id, agent, owner, question, text, sources, status, key, kind, title, created_at,
                          expires_at
                   FROM turns WHERE meeting_id = %s ORDER BY created_at DESC LIMIT 100""", (meeting_id,),
            )).fetchall()
        latest = next((item for item in questions if item["state"] != "skipped_busy"), None)
        skipped = next((item for item in questions if item["state"] == "skipped_busy"), None)
        pending = latest is not None and latest["state"] == "pending"
        answer_status = "saved" if answer else None
        if latest and latest["state"] in ("pending", "failed", "interrupted"):
            answer_status = {"pending": "pending", "failed": "answer_failed", "interrupted": "interrupted"}[latest["state"]]
        return Session(
            id=row["id"], platform=Platform(row["platform"]), name=row["name"],
            url_digest=row["url_digest"], agent_token="", agent_token_digest=row["agent_token_digest"],
            status=Status(row["status"]), bot_id=row["provider_id"], reason=row["reason"], created_at=row["created_at"],
            updated_at=row["provider_updated_at"], leave_requested=row["leave_requested"],
            leave_accepted=row["leave_accepted"], knowledge_id=row["knowledge_id"],
            utterances=deque((Utterance(**item) for item in reversed(transcript)), maxlen=300),
            latest_question=latest["question"] if latest else (answer["question"] if answer else None),
            latest_question_start=latest["start_seconds"] if latest else -1,
            question_delivery_id=latest["delivery_id"] if pending else None,
            question_received_at=latest["received_at"] if pending else None,
            skipped_question=skipped["question"] if skipped else None,
            answer_question=answer["question"] if answer else None,
            answer=answer["answer"] if answer else None,
            answer_sources=answer["sources"] if answer else [],
            answer_status=answer_status,
            started_by=str(row["started_by"]) if row["started_by"] else None,
            handover=Handover(**row["handover"]) if row["handover"] else None,
            agents={str(item["id"]): RemoteAgent(Profile.of(item)) for item in agents},
            turns=[Turn(**item | {"sources": tuple(Source(**source) for source in item["sources"])})
                   for item in reversed(turns)],
        )

    async def save(self, session):
        async with self.db.transaction() as conn:
            await self._write_state(conn, session)

    async def record(
        self, event: MeetingEvent, session: Session, *, finished: bool,
        question: tuple[str, str] | None, received_at: datetime,
    ) -> bool:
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
                if question:
                    if question[1] == "pending":
                        # Only a greeting can still be pending here, and this question replaces it.
                        await conn.execute(
                            "UPDATE meeting_questions SET state = 'interrupted' WHERE meeting_id = %s AND state = 'pending'",
                            (session.id,),
                        )
                    await conn.execute(
                        """INSERT INTO meeting_questions (meeting_id, delivery_id, question, state, received_at)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (session.id, event.delivery_id, *question, received_at),
                    )
            if finished:
                await conn.execute(
                    "UPDATE meeting_questions SET state = 'interrupted' WHERE meeting_id = %s AND state = 'pending'",
                    (session.id,),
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
            await self._finish_question(conn, session.id, event_id, "answered")

    async def finish_question(self, session, event_id: str, state: str):
        async with self.db.transaction() as conn:
            await self._finish_question(conn, session.id, event_id, state)

    @staticmethod
    async def _finish_question(conn, meeting_id, event_id, state):
        await conn.execute(
            """UPDATE meeting_questions SET state = %s
               WHERE meeting_id = %s AND delivery_id = %s AND state = 'pending'""",
            (state, meeting_id, event_id),
        )

    async def add_turn(self, meeting_id: UUID, turn: Turn) -> Turn | None:
        """Record a new turn. If the agent already used this key here, return the turn it belongs to instead."""
        async with self.db.transaction() as conn:
            added = await conn.execute(
                """INSERT INTO turns (id, meeting_id, agent_id, agent, owner, question, text, sources, status, key,
                                      kind, title, created_at, expires_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (turn.id, meeting_id, turn.agent_id, turn.agent, turn.owner, turn.question, turn.text,
                 Jsonb([asdict(source) for source in turn.sources]), turn.status, turn.key, turn.kind,
                 turn.title, turn.created_at, turn.expires_at),
            )
            if added.rowcount:
                return None
            row = await (await conn.execute(
                """SELECT id, agent_id, agent, owner, question, text, status, key, kind, title, created_at, expires_at
                   FROM turns
                   WHERE meeting_id = %s AND agent_id = %s AND key = %s""", (meeting_id, turn.agent_id, turn.key),
            )).fetchone()
            return Turn(**row)

    async def save_turn(self, turn: Turn) -> None:
        async with self.db.transaction() as conn:
            await conn.execute(
                "UPDATE turns SET status = %s, expires_at = %s WHERE id = %s", (turn.status, turn.expires_at, turn.id))

    async def save_handover(self, meeting_id: UUID, handover: Handover | None) -> None:
        async with self.db.transaction() as conn:
            await conn.execute("UPDATE meetings SET handover = %s WHERE id = %s",
                               (Jsonb(asdict(handover)) if handover else None, meeting_id))

    async def expire_turns(self) -> None:
        """After a restart nobody is waiting for these any more."""
        async with self.db.transaction() as conn:
            await conn.execute("UPDATE turns SET status = 'expired' WHERE status = ANY(%s)", (list(OPEN),))

    async def archive(self, meeting_id: UUID):
        """Decisions and action items as the operator corrected them, unless the meeting is from before that was kept."""
        async with self.db.transaction() as conn:
            row = await (await conn.execute(
                """SELECT m.name, m.created_at, m.summary, j.state AS summary_status, j.error AS summary_error,
                          EXISTS (SELECT 1 FROM removed_outcomes WHERE meeting_id = m.id) AS corrected
                   FROM meetings m LEFT JOIN jobs j ON j.kind = 'summary' AND j.target_id = m.id
                   WHERE m.id = %s""", (meeting_id,),
            )).fetchone()
            if row is None:
                return None
            kept = await (await conn.execute(
                """SELECT kind, text, nullif(owner, '') AS owner, nullif(due, '') AS due FROM outcomes
                   WHERE meeting_id = %s ORDER BY at_seconds, created_at""", (meeting_id,))).fetchall()
            corrected = row.pop("corrected")
            if row["summary"] and (kept or corrected):
                row["summary"] |= {
                    "decisions": [item["text"] for item in kept if item["kind"] == "decision"],
                    "action_items": [{"task": item["text"], "owner": item["owner"], "due": item["due"]}
                                     for item in kept if item["kind"] == "commitment"]}
            return row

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
