import os
from contextlib import asynccontextmanager
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import dict_row


class Postgres:
    def __init__(self, dsn: str, knowledge_enabled: bool = True):
        self.dsn = dsn
        self.knowledge_enabled = knowledge_enabled

    @classmethod
    def from_env(cls):
        dsn = os.getenv("OPENMEET_DATABASE_URL", "").strip()
        if not dsn:
            return None
        return cls(dsn, os.getenv("OPENMEET_ENABLE_KNOWLEDGE", "1") == "1")

    @asynccontextmanager
    async def transaction(self):
        conn = await AsyncConnection.connect(self.dsn, connect_timeout=5, row_factory=dict_row)
        async with conn:
            yield conn

    async def migrate(self):
        directory = Path(__file__).resolve().parents[2] / "migrations"
        files = ["001_meetings.sql"]
        if self.knowledge_enabled:
            files.append("002_knowledge.sql")
        files.append("003_meeting_questions.sql")
        if self.knowledge_enabled:
            files += ["004_knowledge_spoken_answers.sql", "005_embedding_model.sql"]
        files += ["006_agents.sql", "007_operator_sessions.sql", "008_actions.sql", "009_teamwork.sql", "010_tasks.sql",
                  "011_outcomes.sql", "012_corrections.sql"]
        async with self.transaction() as conn:
            await conn.execute("SELECT pg_advisory_xact_lock(64300526)")
            await conn.execute("CREATE TABLE IF NOT EXISTS migrations (name text PRIMARY KEY)")
            for name in files:
                applied = await (await conn.execute("SELECT 1 FROM migrations WHERE name = %s", (name,))).fetchone()
                if applied is None:
                    await conn.execute((directory / name).read_text())
                    await conn.execute("INSERT INTO migrations (name) VALUES (%s)", (name,))
