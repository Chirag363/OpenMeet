import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from openmeet_api.core.db import Postgres


LIFETIME = timedelta(days=30)


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


@dataclass(frozen=True)
class SignIn:
    id: UUID
    token_digest: bytes = field(repr=False)
    device: str
    created_at: datetime
    expires_at: datetime


class SignIns:
    """Read from memory, because there is one API process, and kept in PostgreSQL to outlast a restart."""

    def __init__(self, admin_token: str, db: Postgres | None):
        self.issuer = digest(admin_token)[:8]
        self.db = db
        self.known: dict[bytes, SignIn] = {}

    async def load(self) -> None:
        if self.db is None:
            return
        async with self.db.transaction() as conn:
            await conn.execute("DELETE FROM operator_sessions WHERE expires_at < now() OR issuer <> %s", (self.issuer,))
            rows = await (await conn.execute(
                "SELECT id, token_digest, device, created_at, expires_at FROM operator_sessions")).fetchall()
        self.known = {row["token_digest"]: SignIn(**row) for row in rows}

    def find(self, token: str) -> SignIn | None:
        found = self.known.get(digest(token))
        return found if found and found.expires_at > datetime.now(timezone.utc) else None

    def list(self) -> list[SignIn]:
        now = datetime.now(timezone.utc)
        return sorted((item for item in self.known.values() if item.expires_at > now),
                      key=lambda item: item.created_at, reverse=True)

    async def create(self, device: str) -> tuple[SignIn, str]:
        token, now = f"oms_{secrets.token_urlsafe(32)}", datetime.now(timezone.utc)
        item = SignIn(uuid4(), digest(token), device or "Unknown device", now, now + LIFETIME)
        if self.db:
            async with self.db.transaction() as conn:
                await conn.execute(
                    "INSERT INTO operator_sessions (id, token_digest, issuer, device, created_at, expires_at)"
                    " VALUES (%s, %s, %s, %s, %s, %s)",
                    (item.id, item.token_digest, self.issuer, item.device, item.created_at, item.expires_at))
        self.known[item.token_digest] = item
        return item, token

    async def end(self, signin_id: UUID) -> bool:
        item = next((item for item in self.known.values() if item.id == signin_id), None)
        if item is None:
            return False
        if self.db:
            async with self.db.transaction() as conn:
                await conn.execute("DELETE FROM operator_sessions WHERE id = %s", (signin_id,))
        self.known.pop(item.token_digest, None)
        return True
