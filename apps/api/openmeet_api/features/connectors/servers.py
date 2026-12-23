"""The operator's own MCP servers. Every tool starts turned off, until the operator says what it may do."""

import asyncio
import json
from contextlib import asynccontextmanager
from typing import Literal
from uuid import UUID

import httpx2
from cryptography.fernet import InvalidToken
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from openmeet_api.core.credentials import CredentialStore
from openmeet_api.core.net import AddressError, check_url, public_client
from openmeet_api.features.connectors.writes import Failed, Unconfirmed
from openmeet_api.gateway.policy import Visibility


Effect = Literal["off", "read_only", "sensitive_write"]
FIELDS = "id, name, address, tools"
MAX_TOOLS = 100


def _reason(error: BaseException) -> str:
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    while error is not None:
        if isinstance(error, AddressError):
            return str(error)
        if isinstance(error, httpx2.HTTPStatusError):
            return f"The server answered HTTP {error.response.status_code}"
        if isinstance(error, TimeoutError | httpx2.TimeoutException):
            return "The server took too long to respond"
        error = error.__cause__ or error.__context__
    return "Could not talk to this MCP server. Check its address and token"


class ToolServers:
    def __init__(self, db, keys: CredentialStore):
        self.db = db
        self.keys = keys

    async def _query(self, query: str, values: tuple = ()) -> list[dict]:
        async with self.db.transaction() as conn:
            return await (await conn.execute(query, values)).fetchall()

    async def all(self) -> list[dict]:
        return await self._query(f"SELECT {FIELDS} FROM tool_servers ORDER BY lower(name)")

    @asynccontextmanager
    async def _connect(self, url: str, token: str):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with public_client(headers=headers, timeout=httpx2.Timeout(20, connect=8)) as http:
            async with Client(streamable_http_client(url, http_client=http), validate_tool_results=False) as client:
                yield client

    async def _read_tools(self, url: str, token: str) -> list[dict]:
        try:
            async with asyncio.timeout(25), self._connect(url, token) as client:
                found, cursor = [], None
                while len(found) < MAX_TOOLS:
                    page = await client.list_tools(cursor=cursor)
                    found += page.tools
                    cursor = page.next_cursor
                    if not cursor:
                        break
        except Exception as error:
            raise Failed(_reason(error)) from None
        return [{
            "name": tool.name, "description": (tool.description or tool.title or "")[:1000],
            "schema": tool.input_schema, "effect": "off", "visibility": "private_only",
            # What the server claims. Shown as a hint, and never acted on.
            "says_read_only": bool(tool.annotations and tool.annotations.read_only_hint),
        } for tool in found[:MAX_TOOLS]]

    async def add(self, name: str, url: str, token: str) -> dict:
        address = check_url(url)
        if self.keys.cipher is None:
            raise Failed("Set OPENMEET_ENCRYPTION_KEY to save an MCP server")
        tools = await self._read_tools(url, token)
        secret = self.keys.cipher.encrypt(json.dumps({"url": url, "token": token}).encode())
        try:
            row, = await self._query(
                f"INSERT INTO tool_servers (name, address, secret, tools) VALUES (%s, %s, %s, %s) RETURNING {FIELDS}",
                (name, address, secret, Jsonb(tools)))
        except UniqueViolation:
            raise Failed("Another server already has that name") from None
        return row

    async def _open(self, row: dict) -> dict:
        if self.keys.cipher is None:
            raise Failed("Set OPENMEET_ENCRYPTION_KEY to use this MCP server")
        try:
            return json.loads(self.keys.cipher.decrypt(bytes(row["secret"])))
        except InvalidToken:
            raise Failed("This server was saved with another encryption key. Remove it and add it again") from None

    async def refresh(self, server_id: UUID) -> dict | None:
        """Read the tools again. One that changed must be rated again, because the rating was for the old one."""
        rows = await self._query("SELECT * FROM tool_servers WHERE id = %s", (server_id,))
        if not rows:
            return None
        known = {tool["name"]: tool for tool in rows[0]["tools"]}
        tools = await self._read_tools(**await self._open(rows[0]))
        for tool in tools:
            old = known.get(tool["name"])
            if old and all(old[field] == tool[field] for field in ("description", "schema")):
                tool |= {"effect": old["effect"], "visibility": old["visibility"]}
        return await self._save(server_id, tools)

    async def _save(self, server_id: UUID, tools: list[dict]) -> dict | None:
        rows = await self._query(
            f"UPDATE tool_servers SET tools = %s WHERE id = %s RETURNING {FIELDS}", (Jsonb(tools), server_id))
        return rows[0] if rows else None

    async def rate(self, server_id: UUID, tool: str, effect: Effect, visibility: Visibility) -> dict | None:
        async with self.db.transaction() as conn:
            row = await (await conn.execute(
                "SELECT tools FROM tool_servers WHERE id = %s FOR UPDATE", (server_id,))).fetchone()
            if row is None or not any(item["name"] == tool for item in row["tools"]):
                return None
            tools = [item | {"effect": effect, "visibility": visibility} if item["name"] == tool else item
                     for item in row["tools"]]
            return await (await conn.execute(
                f"UPDATE tool_servers SET tools = %s WHERE id = %s RETURNING {FIELDS}",
                (Jsonb(tools), server_id))).fetchone()

    async def delete(self, server_id: UUID) -> bool:
        return bool(await self._query("DELETE FROM tool_servers WHERE id = %s RETURNING id", (server_id,)))

    async def call(self, server: str, tool: str, arguments: dict, *, effect: Effect) -> str:
        """Run a tool that is still rated the way the caller expects."""
        rows = await self._query("SELECT * FROM tool_servers WHERE name = %s", (server,))
        rated = rows and next((item for item in rows[0]["tools"] if item["name"] == tool), None)
        if not rated or rated["effect"] != effect:
            raise Failed("This tool was removed, or its settings changed")
        secret, sent = await self._open(rows[0]), False
        try:
            async with asyncio.timeout(25), self._connect(**secret) as client:
                sent = True
                result = await client.call_tool(tool, arguments)
        except Exception as error:
            raise (Unconfirmed if sent else Failed)(_reason(error)) from None
        text = "\n".join(item.text for item in result.content if item.type == "text")
        if not text and result.structured_content:
            text = json.dumps(result.structured_content, ensure_ascii=False)
        if result.is_error:
            raise Failed(text[:300] or "The tool reported an error")
        return text
