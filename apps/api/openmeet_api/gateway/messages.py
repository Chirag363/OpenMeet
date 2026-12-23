"""Private messages between the operator and the agents in a meeting. People in the call never see them."""

from uuid import UUID


MAX_MESSAGES = 200  # From one agent in one meeting.


class MessageStore:
    def __init__(self, db):
        self.db = db

    async def all(self, meeting_id: UUID, agent_id: str | None = None) -> list[dict]:
        async with self.db.transaction() as conn:
            return (await (await conn.execute(
                """SELECT id, agent_id, agent, from_operator, text, created_at FROM messages
                   WHERE meeting_id = %s AND (%s::text IS NULL OR agent_id = %s)
                   ORDER BY created_at DESC LIMIT 200""", (meeting_id, agent_id, agent_id),
            )).fetchall())[::-1]

    async def add(self, meeting_id: UUID, agent_id: str, agent: str, text: str, *, from_operator: bool) -> bool:
        """False if the agent has sent too many."""
        async with self.db.transaction() as conn:
            added = await conn.execute(
                """INSERT INTO messages (meeting_id, agent_id, agent, from_operator, text)
                   SELECT %s, %s, %s, %s, %s WHERE %s OR
                     (SELECT count(*) FROM messages WHERE meeting_id = %s AND agent_id = %s AND NOT from_operator) < %s""",
                (meeting_id, agent_id, agent, from_operator, text, from_operator, meeting_id, agent_id, MAX_MESSAGES))
            return bool(added.rowcount)
