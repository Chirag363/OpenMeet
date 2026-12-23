"""Meeting events as a live stream (server-sent events). A listener that reconnects first gets what it missed."""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable

from fastapi import Request
from fastapi.responses import StreamingResponse

from openmeet_api.harness import Event, EventBus


PING_SECONDS = 15
MAX_BEHIND = 1000


def _write(event: Event) -> str:
    body = {"id": event.id, "type": event.type, "meeting_id": event.meeting_id, "at": event.at.isoformat(), **event.data}
    return f"id: {event.id}\ndata: {json.dumps(body, default=str)}\n\n"


async def stream(
    bus: EventBus, last_id: int | None, sees: Callable[[Event], bool], allowed: Callable[[], Awaitable[bool]],
) -> AsyncIterator[str]:
    queue: asyncio.Queue[Event] = asyncio.Queue()
    # A listener this far behind is cut off. It reconnects and catches up from its last ID.
    unsubscribe = bus.subscribe(lambda event: queue.put_nowait(event) if queue.qsize() < MAX_BEHIND else None)
    try:
        complete, missed = bus.since(last_id) if last_id is not None else (True, [])
        yield "retry: 2000\n\n"
        if not complete:
            yield 'data: {"type": "stream.reset"}\n\n'  # Some events are gone. Read the state again.
        for event in missed:
            if sees(event):
                yield _write(event)
        while queue.qsize() < MAX_BEHIND:
            try:
                event = await asyncio.wait_for(queue.get(), PING_SECONDS)
            except TimeoutError:
                if not await allowed():
                    return
                yield ": ping\n\n"
                continue
            if sees(event):
                yield _write(event)
    finally:
        unsubscribe()


def respond(request: Request, bus: EventBus, sees, allowed) -> StreamingResponse:
    last = request.headers.get("last-event-id", "")
    return StreamingResponse(
        stream(bus, int(last) if last.isascii() and last.isdigit() else None, sees, allowed),
        media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
