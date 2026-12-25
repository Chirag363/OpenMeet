"""Let your agent take part in meetings through OpenMeet. A thin layer over its MCP server."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client


class OpenMeetError(Exception):
    """OpenMeet refused. The message says why."""


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    captions: list[dict]
    _meeting: "OpenMeet" = field(repr=False)

    async def answer(self, text: str, sources: Sequence[str] = ()) -> dict:
        return await self._meeting.say(text, sources, question_id=self.id)


class OpenMeet:
    """One agent's connection. Use it with `async with`, and the token from the console's Agents page."""

    def __init__(self, token: str, url: str = "http://127.0.0.1:8000/mcp"):
        # wait_for_question and speak hold a request open for up to 50 seconds.
        self._http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=70)
        self._client = Client(streamable_http_client(url, http_client=self._http))

    async def __aenter__(self) -> "OpenMeet":
        await self._http.__aenter__()
        try:
            await self._client.__aenter__()
        except Exception as error:
            await self._http.aclose()
            raise OpenMeetError("Could not connect. Check the token, and that OpenMeet is running at this address") from error
        return self

    async def __aexit__(self, *error) -> None:
        try:
            await self._client.__aexit__(*error)
        finally:
            await self._http.aclose()

    async def call(self, tool: str, **arguments) -> dict:
        """Any OpenMeet tool, by name."""
        result = await self._client.call_tool(tool, arguments)
        if result.is_error:
            raise OpenMeetError(result.content[0].text if result.content else f"{tool} failed")
        return result.structured_content or {}

    async def join(self, meeting_url: str, bot_name: str = "OpenMeet") -> dict:
        return await self.call("join_meeting", meeting_url=meeting_url, bot_name=bot_name)

    async def leave(self) -> dict:
        return await self.call("leave_meeting")

    async def context(self) -> dict:
        return await self.call("get_meeting_context")

    async def questions(
        self, on_message: Callable[[str], Awaitable[None]] | None = None, on_task: Callable[[dict], Awaitable[None]] | None = None,
    ) -> AsyncIterator[Question]:
        """Each question people ask this agent, until it is no longer in the meeting.

        OpenMeet hands over two more things here, once. `on_message` gets each private message from your operator. `on_task`
        gets each task of yours that people stopped or said something about, with its task_id, status, and messages."""
        seen = None
        while True:
            found = await self.call("wait_for_question")
            for handler, items in ((on_message, found.get("messages", [])), (on_task, found.get("task_news", []))):
                for item in items if handler else []:
                    await handler(item)
            if found.get("question_id"):
                if found["question_id"] == seen:
                    await asyncio.sleep(0.5)  # Not answered yet, so OpenMeet offers it again.
                    continue
                seen = found["question_id"]
                yield Question(seen, found["question"], found["recent_captions"], self)
            elif not found["in_meeting"]:
                return

    async def say(self, text: str, sources: Sequence[str] = (), question_id: str | None = None) -> dict:
        """Ask to say something. The status shows whether it is queued, waiting for approval, or private."""
        return await self.call("request_to_speak", text=text, sources=list(sources), question_id=question_id,
                               request_id=str(uuid.uuid4()))
