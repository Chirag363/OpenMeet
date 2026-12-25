import json
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb


TaskStatus = Literal["queued", "running", "waiting", "review", "done", "failed", "stopped"]
NoteKind = Literal["progress", "question", "answer", "change", "approved"]
OPEN: set[TaskStatus] = {"queued", "running", "waiting"}
NEWS = {"answer", "change"}  # What the worker has to hear about.
MAX_LOG = 200
MAX_ATTEMPTS = 3
CODE_PER_MEETING = 5  # Started by people in the call. Each one can spend real money, and nobody approves the start.
SILENT_RUNNER = "2 minutes"  # The coding service checks in every few seconds.
SILENT_AGENT = "1 day"

FIELDS = """id, meeting_id, runner, agent_id, agent, specialist, title, request, asked_by, in_call, private, captions,
    status, approved, log, seen, result, link, preview, state, tokens, attempts, created_at, updated_at"""


def note(kind: NoteKind, text: str) -> dict:
    return {"at": datetime.now(timezone.utc).isoformat(), "kind": kind, "text": text}


class TaskStore:
    def __init__(self, db):
        self.db = db

    async def _rows(self, query: str, values=()) -> list[dict]:
        async with self.db.transaction() as conn:
            return await (await conn.execute(query, values)).fetchall()

    async def _one(self, query: str, values=()) -> dict | None:
        rows = await self._rows(query, values)
        return rows[0] if rows else None

    async def all(self, meeting_id: UUID | None = None) -> list[dict]:
        """With how many of each task's drafts still wait for approval."""
        return await self._rows(
            f"""SELECT {FIELDS}, (SELECT count(*) FROM actions a WHERE a.task_id = tasks.id
                                  AND a.status = 'awaiting_approval') AS drafts
                FROM tasks WHERE %(meeting)s::uuid IS NULL OR meeting_id = %(meeting)s
                ORDER BY (status IN ('review', 'waiting')) DESC, (status IN ('queued', 'running')) DESC,
                         created_at DESC LIMIT 100""", {"meeting": meeting_id})

    async def get(self, task_id: UUID) -> dict | None:
        return await self._one(f"SELECT {FIELDS} FROM tasks WHERE id = %s", (task_id,))

    async def add(self, *, meeting_id: UUID | None, runner: str, agent_id: str, agent: str, title: str, request: str,
                  in_call: bool, limit: int, specialist: dict | None = None, asked_by: str = "", private: bool = False,
                  captions: list | None = None, status: TaskStatus = "queued", key: str | None = None) -> dict | None:
        """None if this meeting has too many. Reporting the same key again returns the first task."""
        async with self.db.transaction() as conn:
            await conn.execute("SELECT pg_advisory_xact_lock(64300528)")
            if key and (row := await (await conn.execute(
                    f"SELECT {FIELDS} FROM tasks WHERE agent_id = %s AND key = %s", (agent_id, key))).fetchone()):
                return row
            count = await (await conn.execute(
                """SELECT count(*) AS total, count(*) FILTER (WHERE runner = 'code' AND in_call) AS code
                   FROM tasks WHERE meeting_id IS NOT DISTINCT FROM %s AND agent_id = %s""",
                (meeting_id, agent_id))).fetchone()
            if count["total"] >= limit or (runner == "code" and in_call and count["code"] >= CODE_PER_MEETING):
                return None
            return await (await conn.execute(
                f"""INSERT INTO tasks (meeting_id, runner, agent_id, agent, specialist, title, request, asked_by, in_call,
                                       private, captions, status, key)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING {FIELDS}""",
                (meeting_id, runner, agent_id, agent, Jsonb(specialist) if specialist else None, title, request, asked_by,
                 in_call, private, Jsonb(captions or []), status, key))).fetchone()

    async def claim(self, runner: str, limit: int) -> dict | None:
        """The next task for this runner, unless enough are being worked on. One that waits for an answer does not count."""
        async with self.db.transaction() as conn:
            await conn.execute("SELECT pg_advisory_xact_lock(64300528)")
            return await (await conn.execute(
                f"""UPDATE tasks SET status = 'running', attempts = attempts + 1, seen = jsonb_array_length(log), updated_at = now()
                    WHERE id = (SELECT id FROM tasks WHERE status = 'queued' AND runner = %s ORDER BY updated_at LIMIT 1)
                      AND (SELECT count(*) FROM tasks WHERE status = 'running' AND runner <> 'agent') < %s
                    RETURNING {FIELDS}""", (runner, limit))).fetchone()

    async def check_in(self, task_id: UUID, *, progress: str = "", question: str = "", tokens: int | None = None,
                       private: bool = False, state: dict | None = None) -> tuple[dict | None, list[dict]]:
        """A worker saying it is still there, with any news of its own. Returns the task, and what the worker has not
        heard yet. Nothing changes once the task has ended."""
        async with self.db.transaction() as conn:
            row = await (await conn.execute(f"SELECT {FIELDS} FROM tasks WHERE id = %s FOR UPDATE", (task_id,))).fetchone()
            if row is None or row["status"] not in OPEN:
                return row, []
            log, news = row["log"], [item for item in row["log"][row["seen"]:] if item["kind"] in NEWS]
            full = len(log) >= MAX_LOG
            if (question or progress) and not full:
                log = [*log, note("question", question) if question else note("progress", progress)]
            status = "waiting" if question and not news and not full else row["status"]
            row = await (await conn.execute(
                f"""UPDATE tasks SET log = %s, seen = %s, status = %s, tokens = coalesce(%s, tokens),
                                     private = private OR %s, state = state || %s, updated_at = now()
                    WHERE id = %s RETURNING {FIELDS}""",
                (Jsonb(log), len(log), status, tokens, private, Jsonb(state or {}), task_id))).fetchone()
            return row, news

    async def pass_on(self, task_id: UUID, text: str) -> dict | None:
        """An answer or a change from people. One of ours that has ended starts again with it. None if it cannot."""
        async with self.db.transaction() as conn:
            row = await (await conn.execute(f"SELECT {FIELDS} FROM tasks WHERE id = %s FOR UPDATE", (task_id,))).fetchone()
            if row is None or (row["runner"] == "agent" and row["status"] not in OPEN):
                return None
            answers, again = row["status"] == "waiting", row["status"] not in OPEN
            entry = [note("answer" if answers else "change", text)] if text else []
            return await (await conn.execute(
                f"""UPDATE tasks SET log = log || %s, status = %s, attempts = CASE WHEN %s THEN 0 ELSE attempts END,
                                     approved = false, updated_at = now() WHERE id = %s RETURNING {FIELDS}""",
                (Jsonb(entry), "running" if answers else "queued" if again else row["status"], again, task_id),
            )).fetchone()

    async def finish(self, task_id: UUID, status: TaskStatus, *, result: str = "", link: str = "", preview: str = "",
                     tokens: int | None = None, private: bool = False, state: dict | None = None) -> dict | None:
        """None if it was stopped or deleted meanwhile. If someone asked for a change that the worker never heard about, it
        is queued again instead."""
        return await self._one(
            f"""UPDATE tasks SET status = CASE WHEN runner <> 'agent' AND EXISTS (
                                     SELECT 1 FROM jsonb_array_elements(log) WITH ORDINALITY AS entry(item, number)
                                     WHERE number > seen AND item->>'kind' = ANY(%s)) THEN 'queued' ELSE %s END,
                                 result = %s, link = coalesce(nullif(%s, ''), link),
                                 preview = coalesce(nullif(%s, ''), preview), tokens = coalesce(%s, tokens),
                                 private = private OR %s, state = state || %s, approved = false, updated_at = now()
                WHERE id = %s AND status IN ('running', 'waiting') RETURNING {FIELDS}""",
            (list(NEWS), status, result, link, preview, tokens, private, Jsonb(state or {}), task_id))

    async def resume(self, task_id: UUID) -> dict | None:
        """Nobody answered its question, so it goes on without."""
        return await self._one(
            f"UPDATE tasks SET status = 'running', updated_at = now() WHERE id = %s AND status = 'waiting' RETURNING {FIELDS}",
            (task_id,))

    async def stop(self, task_id: UUID) -> dict | None:
        return await self._one(
            f"""UPDATE tasks SET status = 'stopped', updated_at = now()
                WHERE id = %s AND status IN ('queued', 'running', 'waiting', 'review') RETURNING {FIELDS}""", (task_id,))

    async def approve(self, task_id: UUID) -> dict | None:
        """The coding service publishes it next. Only one of two approvals at the same moment counts."""
        return await self._one(
            f"""UPDATE tasks SET approved = true, status = 'queued', attempts = 0, log = log || %s, updated_at = now()
                WHERE id = %s AND status = 'review' RETURNING {FIELDS}""",
            (Jsonb([note("approved", "Approved in the console")]), task_id))

    async def recover(self) -> None:
        """After a restart nobody is working on these any more."""
        await self._release("runner = 'openmeet'")

    async def tidy(self) -> list[dict]:
        """Take back work from a runner or an agent that has gone quiet."""
        released = await self._release(f"runner = 'code' AND updated_at < now() - interval '{SILENT_RUNNER}'")
        return released + await self._rows(
            f"""UPDATE tasks SET status = 'failed', result = 'This agent stopped reporting on it', updated_at = now()
                WHERE runner = 'agent' AND status IN ('running', 'waiting')
                  AND updated_at < now() - interval '{SILENT_AGENT}' RETURNING {FIELDS}""")

    async def _release(self, which: str) -> list[dict]:
        return await self._rows(
            f"""UPDATE tasks SET status = CASE WHEN attempts < {MAX_ATTEMPTS} THEN 'queued' ELSE 'failed' END, updated_at = now(),
                                 result = CASE WHEN attempts < {MAX_ATTEMPTS} THEN result ELSE 'It stopped three times' END
                WHERE status IN ('running', 'waiting') AND {which} RETURNING {FIELDS}""")

    async def drafts(self, task_id: UUID) -> list[dict]:
        return await self._rows(
            "SELECT app, fields, status FROM actions WHERE task_id = %s ORDER BY created_at", (task_id,))


SPECIALIST = "id, kind, name, purpose, instructions, tools, repository, minutes, max_tokens, enabled"


class NameTaken(Exception):
    pass


class SpecialistStore:
    def __init__(self, db):
        self.db = db

    async def _one(self, query: str, values: tuple) -> dict | None:
        async with self.db.transaction() as conn:
            try:
                return await (await conn.execute(query, values)).fetchone()
            except UniqueViolation:
                await conn.rollback()
                raise NameTaken from None

    async def all(self) -> list[dict]:
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                f"SELECT {SPECIALIST} FROM specialists ORDER BY (kind = 'temporary'), lower(name)")).fetchall()

    async def add(self, **values) -> dict:
        columns = list(values)
        return await self._one(
            f"INSERT INTO specialists ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))}) RETURNING {SPECIALIST}",
            tuple(values.values()))

    async def update(self, specialist_id: UUID, **values) -> dict | None:
        return await self._one(
            f"UPDATE specialists SET {', '.join(f'{name} = %s' for name in values)} WHERE id = %s RETURNING {SPECIALIST}",
            (*values.values(), specialist_id))

    async def delete(self, specialist_id: UUID) -> bool:
        """The pattern for temporary agents stays. It can be turned off."""
        return await self._one("DELETE FROM specialists WHERE id = %s AND kind <> 'temporary' RETURNING id",
                               (specialist_id,)) is not None
