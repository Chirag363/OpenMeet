from uuid import UUID

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb


FIELDS = "id, meeting_id, agent_id, agent, kind, app, fields, note, question, status, result, link, created_at, task_id"
OPEN = ["awaiting_approval", "failed", "unconfirmed"]  # The operator can still run or dismiss these.
MAX_WAITING = 20


class TooMany(Exception):
    pass


class ActionStore:
    def __init__(self, db):
        self.db = db

    async def all(self, meeting_id: UUID | None = None) -> list[dict]:
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                f"""SELECT {FIELDS} FROM actions WHERE %(meeting)s::uuid IS NULL OR meeting_id = %(meeting)s
                    ORDER BY (status = 'awaiting_approval') DESC, created_at DESC LIMIT 100""",
                {"meeting": meeting_id})).fetchall()

    async def add(self, *, meeting_id: UUID | None, agent_id: str, agent: str, kind: str, app: str, fields: dict,
                  note: str, question: str | None, task_id: UUID | None = None) -> tuple[dict, bool]:
        """The draft, and whether it is new. Asking again for the same thing returns the one that is waiting."""
        async with self.db.transaction() as conn:
            # One at a time, so the limit holds when several are drafted at once.
            await conn.execute("SELECT pg_advisory_xact_lock(64300527)")
            waiting = await (await conn.execute(
                """SELECT count(*) AS total FROM actions
                   WHERE status = 'awaiting_approval' AND meeting_id IS NOT DISTINCT FROM %s""",
                (meeting_id,))).fetchone()
            row = await (await conn.execute(
                f"""SELECT {FIELDS} FROM actions WHERE status = 'awaiting_approval' AND agent_id = %s AND app = %s
                    AND meeting_id IS NOT DISTINCT FROM %s AND fields = %s""",
                (agent_id, app, meeting_id, Jsonb(fields)))).fetchone()
            if row:
                return row, False
            if waiting["total"] >= MAX_WAITING:
                raise TooMany
            return await (await conn.execute(
                f"""INSERT INTO actions (meeting_id, agent_id, agent, kind, app, fields, note, question, task_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING {FIELDS}""",
                (meeting_id, agent_id, agent, kind, app, Jsonb(fields), note, question, task_id))).fetchone(), True

    async def get(self, action_id: UUID) -> dict | None:
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                f"SELECT {FIELDS} FROM actions WHERE id = %s", (action_id,))).fetchone()

    async def claim(self, action_id: UUID, status: str, fields: dict) -> dict | None:
        """Take an open action. Only one of two approvals at the same moment gets it."""
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                f"""UPDATE actions SET status = %s, fields = %s, result = '', link = ''
                    WHERE id = %s AND status = ANY(%s) RETURNING {FIELDS}""",
                (status, Jsonb(fields), action_id, OPEN))).fetchone()

    async def finish(self, action_id: UUID, status: str, result: str, link: str) -> dict | None:
        async with self.db.transaction() as conn:
            return await (await conn.execute(
                f"UPDATE actions SET status = %s, result = %s, link = %s WHERE id = %s RETURNING {FIELDS}",
                (status, result, link, action_id))).fetchone()

    async def recover(self) -> None:
        """After a restart, nobody knows how these ended."""
        async with self.db.transaction() as conn:
            await conn.execute(
                """UPDATE actions SET status = 'unconfirmed', result = 'OpenMeet restarted while this was running'
                   WHERE status = 'running'""")


PERSON = "id, name, aliases, email, github, slack"


class NameTaken(Exception):
    pass


class PeopleStore:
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
            return await (await conn.execute(f"SELECT {PERSON} FROM people ORDER BY lower(name)")).fetchall()

    async def add(self, name: str, aliases: str, email: str, github: str, slack: str) -> dict:
        return await self._one(
            f"""INSERT INTO people (name, aliases, email, github, slack) VALUES (%s, %s, %s, %s, %s)
                RETURNING {PERSON}""", (name, aliases, email, github, slack))

    async def update(self, person_id: UUID, name: str, aliases: str, email: str, github: str, slack: str) -> dict | None:
        return await self._one(
            f"""UPDATE people SET name = %s, aliases = %s, email = %s, github = %s, slack = %s WHERE id = %s
                RETURNING {PERSON}""", (name, aliases, email, github, slack, person_id))

    async def delete(self, person_id: UUID) -> bool:
        return await self._one("DELETE FROM people WHERE id = %s RETURNING id", (person_id,)) is not None

    async def find(self, spoken: str) -> list[dict]:
        """Who a name could mean. A full name or alias settles it. Otherwise a first name will do."""
        wanted = spoken.strip().removeprefix("@").casefold()
        people = await self.all()
        exact = [person for person in people if wanted in {
            name.strip().casefold() for name in (person["name"], *person["aliases"].split(","))}]
        return exact or [person for person in people if person["name"].casefold().split()[0] == wanted]
