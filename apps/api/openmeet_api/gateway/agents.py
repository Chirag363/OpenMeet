import asyncio
import hashlib
import secrets
from dataclasses import dataclass
from uuid import UUID

from psycopg.errors import UniqueViolation

from openmeet_api.gateway import policy
from openmeet_api.gateway.policy import Refused, Risk, Visibility
from openmeet_api.harness import AgentFailure, Question, Reply


@dataclass(frozen=True)
class Profile:
    """An outside agent as the operator set it up."""

    id: str
    name: str
    owner: str
    risk: Risk
    visibility: Visibility

    @classmethod
    def of(cls, row: dict) -> "Profile":
        return cls(str(row["id"]), row["name"], row["owner"], row["risk"], row["visibility"])

    def allows(self, action: str) -> bool:
        return policy.allows(self.risk, self.visibility, action)


class RemoteAgent:
    """An outside agent in one meeting. A question waits here until the agent answers it over the gateway."""

    def __init__(self, profile: Profile):
        self.profile = profile
        self.waiting: dict[str, tuple[Question, asyncio.Future[Reply]]] = {}

    @property
    def id(self) -> str:
        return self.profile.id

    @property
    def name(self) -> str:
        return self.profile.name

    @property
    def owner(self) -> str:
        return self.profile.owner

    def available(self) -> bool:
        return self.profile.allows("request_to_speak")

    async def answer(self, question: Question) -> Reply:
        future = asyncio.get_running_loop().create_future()
        self.waiting[question.id] = question, future
        try:
            return await future
        finally:
            self.waiting.pop(question.id, None)

    def leave(self) -> None:
        for _, future in self.waiting.values():
            if not future.done():
                future.set_exception(AgentFailure("agent_left"))


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def new_token() -> str:
    return f"oma_{secrets.token_urlsafe(32)}"


FIELDS = "id, name, owner, risk, visibility, created_at, last_used_at"


class AgentStore:
    def __init__(self, db):
        self.db = db

    async def _one(self, query: str, values: tuple) -> dict | None:
        async with self.db.transaction() as conn:
            try:
                return await (await conn.execute(query, values)).fetchone()
            except UniqueViolation:
                await conn.rollback()
                raise Refused("Another agent already has that name") from None

    async def list(self) -> list[dict]:
        async with self.db.transaction() as conn:
            return await (await conn.execute(f"SELECT {FIELDS} FROM agents ORDER BY created_at")).fetchall()

    async def create(self, name: str, owner: str, risk: Risk, visibility: Visibility) -> tuple[dict, str]:
        token = new_token()
        return await self._one(
            f"INSERT INTO agents (name, owner, risk, visibility, token_digest) VALUES (%s, %s, %s, %s, %s) RETURNING {FIELDS}",
            (name, owner, risk, visibility, digest(token))), token

    async def update(self, agent_id: UUID, name: str, owner: str, risk: Risk, visibility: Visibility) -> dict | None:
        return await self._one(
            f"UPDATE agents SET name = %s, owner = %s, risk = %s, visibility = %s WHERE id = %s RETURNING {FIELDS}",
            (name, owner, risk, visibility, agent_id))

    async def replace_token(self, agent_id: UUID) -> tuple[dict | None, str]:
        token = new_token()
        return await self._one(
            f"UPDATE agents SET token_digest = %s WHERE id = %s RETURNING {FIELDS}", (digest(token), agent_id)), token

    async def delete(self, agent_id: UUID) -> bool:
        return await self._one("DELETE FROM agents WHERE id = %s RETURNING id", (agent_id,)) is not None

    async def get(self, agent_id: UUID) -> Profile | None:
        row = await self._one(f"SELECT {FIELDS} FROM agents WHERE id = %s", (agent_id,))
        return Profile.of(row) if row else None

    async def authenticate(self, token: str) -> Profile | None:
        row = await self._one(
            f"UPDATE agents SET last_used_at = now() WHERE token_digest = %s RETURNING {FIELDS}", (digest(token),))
        return Profile.of(row) if row else None

    async def attach(self, meeting_id: UUID, agent_id: str) -> None:
        async with self.db.transaction() as conn:
            await conn.execute(
                "INSERT INTO meeting_agents (meeting_id, agent_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (meeting_id, agent_id))

    async def detach(self, meeting_id: UUID, agent_id: str) -> None:
        async with self.db.transaction() as conn:
            await conn.execute(
                "DELETE FROM meeting_agents WHERE meeting_id = %s AND agent_id = %s", (meeting_id, agent_id))
