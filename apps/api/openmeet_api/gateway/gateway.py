"""What outside agents can do in a meeting. MCP and the live event stream are thin layers over this."""

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import ValidationError

from openmeet_api.features.actions.actions import Asker, Rejected
from openmeet_api.features.meetings.floor import APPROVAL_LIFETIME, QUEUE_LIFETIME
from openmeet_api.features.meetings.links import identify_platform
from openmeet_api.features.meetings.routes import StartMeeting, leave_meeting, set_sharing, start_meeting
from openmeet_api.features.meetings.session import Session, digest
from openmeet_api.gateway.agents import AgentStore, Profile, RemoteAgent
from openmeet_api.gateway.messages import MessageStore
from openmeet_api.gateway.policy import Refused, first_status
from openmeet_api.harness import OPEN, Event, Reply, Source, Turn, plain, without_citations
from openmeet_api.transports.base import Status


logger = logging.getLogger("openmeet.gateway")
MAX_TEXT = 1000
MAX_WORK, MAX_LINES = 1500, 30  # What people can still read on the shared screen.
WORK_LIFETIME = timedelta(minutes=30)
MAX_OPEN_TURNS = 5


class Gateway:
    def __init__(self, state, store: AgentStore | None):
        self.state = state
        self.store = store
        self.messages = MessageStore(store.db) if store else None
        self._joining = asyncio.Lock()  # Two agents with one link must not send two bots.

    @property
    def live(self) -> Session | None:
        return self.state.probe.active if self.state.probe else None

    async def meeting(self, agent: Profile, meeting_id: UUID | None = None) -> Session:
        """The agent's current meeting, or one it was in. Other meetings look the same as ones that never existed."""
        session = self.live if meeting_id is None else await self.state.probe.get(meeting_id)
        if session is None or agent.id not in session.agents:
            raise Refused("You are not in a meeting. Call join_meeting first." if meeting_id is None
                          else "You were not in that meeting")
        return session

    @staticmethod
    def require(agent: Profile, action: str, message: str) -> None:
        if not agent.allows(action):
            raise Refused(f"{message} The operator can change this on OpenMeet's Agents page.")

    async def join(self, agent: Profile, url: str, bot_name: str) -> Session:
        try:
            identify_platform(url)
        except ValueError:
            raise Refused("Enter a Google Meet or Zoom HTTPS join link") from None
        async with self._joining:
            session = self.live
            if session:
                if session.url_digest != digest(url.strip()):
                    raise Refused("The bot is in another meeting. It can only be in one at a time.")
            else:
                self.require(agent, "send_bot", "You may join a meeting the bot is already in, but not send the bot.")
                try:
                    body = StartMeeting(meeting_url=url, bot_name=bot_name)
                except ValidationError:
                    raise Refused("Enter a bot name of up to 60 characters") from None
                session = await start_meeting(self.state, uuid4(), body, started_by=agent.id)
                if session.status == Status.FAILED:
                    raise Refused("The meeting provider refused to send the bot")
            await self.attach(session, agent)
            self.touch(agent)
            return session

    async def attach(self, session: Session, agent: Profile) -> None:
        if session.status.terminal:
            raise Refused("That meeting has ended")
        if session.leave_requested:
            raise Refused("The bot is just leaving that meeting. Try again in a moment.")
        if agent.id not in session.agents:
            await self.store.attach(session.id, agent.id)
            session.agents[agent.id] = RemoteAgent(agent)
            self.state.probe.bus.publish("agent.attached", session.id, agent=agent.id)

    async def detach(self, session: Session, agent_id: str) -> bool:
        """True if the bot leaves too, which it does when the last agent goes from a meeting an agent started."""
        remote = session.agents.pop(agent_id, None)
        if remote is None:
            return False
        await self.store.detach(session.id, agent_id)
        remote.leave()
        self.state.floor.drop_turns(session, agent_id=agent_id)
        if session.handover and session.handover.agent_id == agent_id:
            await self.state.floor.hand_over(session, None)
        self.state.probe.bus.publish("agent.detached", session.id, agent=agent_id)
        return await self.leave_if_empty(session)

    async def leave_if_empty(self, session: Session) -> bool:
        """The server also calls this every few seconds, in case the provider could not take the bot out yet."""
        if (session.agents or not session.started_by or session.status.terminal or session.leave_requested
                or self._joining.locked()):
            return False
        try:
            await leave_meeting(self.state, session)
        except HTTPException as error:
            logger.warning("The bot could not leave yet (%s)", error.detail)
            return False
        return True

    async def share(self, agent: Profile, on: bool) -> None:
        self.require(agent, "share_screen", "You may not share the screen.")
        await set_sharing(self.state, await self.meeting(agent), on)

    async def request(self, agent: Profile, text: str, sources: list[str], question_id: str | None,
                      key: str | None, private: bool = False) -> Turn:
        """Ask to say something. What happens next depends on the agent's policy. The operator always sees a
        `private` one first, because the agent says it holds something of theirs."""
        self.require(agent, "request_to_speak", "You may listen but not speak.")
        session, floor = await self.meeting(agent), self.state.floor
        text = text.strip()
        if len(text) <= MAX_TEXT:  # Cleaning up a much longer one would hold up every call.
            text = plain(text)
        if not 0 < len(text) <= MAX_TEXT or not without_citations(text):
            raise Refused(f"Say something between 1 and {MAX_TEXT} characters long")
        if len(sources) > 10 or any(not 0 < len(name) <= 200 for name in sources):
            raise Refused("Give up to 10 sources, each a short name")
        if key is not None and not 0 < len(key) <= 200:
            raise Refused("Use a request_id of up to 200 characters")
        # A retry comes first: by now the question may be answered, or the queue full.
        if key and (earlier := next((item for item in session.turns if (item.agent_id, item.key) == (agent.id, key)), None)):
            return self._same(earlier, text)
        if session.status != Status.LISTENING:
            raise Refused("The bot is not listening in the call yet")
        waiting = session.agents[agent.id].waiting.get(question_id) if question_id else None
        if question_id and waiting is None:
            raise Refused("Nobody is waiting for that answer any more. Leave out question_id to say it anyway.")
        self._limit(session, agent)
        status = first_status(agent.risk, agent.visibility)
        absent = waiting[0].stand_in if waiting else None
        if status == "queued" and (private or (absent and absent.approve)):
            status = "awaiting_approval"
        turn = Turn(
            agent.id, agent.name, absent.person if absent else agent.owner, text, status,
            datetime.now(timezone.utc) + (APPROVAL_LIFETIME if status == "awaiting_approval" else QUEUE_LIFETIME),
            tuple(Source(f"S{index}", name) for index, name in enumerate(sources, 1)),
            waiting[0].text if waiting else None, key,
        )
        filed = await floor.request(session, turn)
        if filed is not turn:
            return self._same(filed, text)
        if waiting:
            if waiting[1].done():  # The question ended, or was answered twice at once.
                floor.set_turn(session, turn, "cancelled")
            else:
                waiting[1].set_result(Reply(text, turn.sources, turn=turn))
        else:
            floor.update(session)
        return turn

    @staticmethod
    def _limit(session: Session, agent: Profile) -> None:
        if sum(item.agent_id == agent.id and item.status in OPEN for item in session.turns) >= MAX_OPEN_TURNS:
            raise Refused("You already have several requests waiting")

    async def show_work(self, agent: Profile, title: str, text: str, key: str | None) -> Turn:
        """Finished work for the shared screen. The operator approves every one, whatever the agent's policy."""
        self.require(agent, "show_work", "You may not show anything in the call.")
        session, title, text = await self.meeting(agent), title.strip(), text.strip()
        if not 0 < len(title) <= 100 or not 0 < len(text) <= MAX_WORK or len(text.splitlines()) > MAX_LINES:
            raise Refused(f"Give a title of up to 100 characters, and text of up to {MAX_WORK} on {MAX_LINES} lines")
        if key is not None and not 0 < len(key) <= 200:
            raise Refused("Use a request_id of up to 200 characters")
        if key and (earlier := next((item for item in session.turns if (item.agent_id, item.key) == (agent.id, key)), None)):
            return self._same(earlier, text)
        if session.status != Status.LISTENING:
            raise Refused("The bot is not listening in the call yet")
        self._limit(session, agent)
        return self._same(await self.state.floor.request(session, Turn(
            agent.id, agent.name, agent.owner, text, "awaiting_approval", datetime.now(timezone.utc) + WORK_LIFETIME,
            key=key, kind="work", title=title)), text)

    async def message(self, session: Session, agent_id: str, name: str, text: str, *, from_operator: bool) -> None:
        if not await self.messages.add(session.id, agent_id, name, text, from_operator=from_operator):
            raise Refused("You have sent too many messages in this meeting")
        self.state.probe.bus.publish("message.added", session.id, agent=agent_id, from_operator=from_operator)

    async def message_operator(self, agent: Profile, text: str) -> None:
        self.require(agent, "message_operator", "You may not send messages.")
        text = text.strip()
        if not 0 < len(text) <= 2000:
            raise Refused("Write between 1 and 2000 characters")
        await self.message(await self.meeting(agent), agent.id, agent.name, text, from_operator=False)

    @staticmethod
    def _same(turn: Turn, text: str) -> Turn:
        if turn.text != text:
            raise Refused("That request_id was already used for something else")
        return turn

    async def cancel(self, agent: Profile, turn_id: UUID) -> Turn:
        session = await self.meeting(agent)
        turn = next((item for item in session.turns if item.id == turn_id and item.agent_id == agent.id), None)
        if turn is None:
            raise Refused("Unknown request")
        if turn.status in ("queued", "awaiting_approval"):
            self.state.floor.set_turn(session, turn, "cancelled")
        elif turn.status == "on_screen":
            self.state.floor.take_down(session)
        return turn

    def touch(self, agent: Profile) -> bool:
        """Note that the agent is there. Work is only passed to agents that would hear about it."""
        if self.live and (remote := self.live.agents.get(agent.id)):
            remote.seen_at = time.monotonic()
        return True

    async def draft(self, agent: Profile, kind: str, **values: str) -> dict:
        """Prepare a change in a connected app. The operator approves every one, whatever the agent's policy."""
        self.require(agent, "draft_action", "You may listen but not ask for changes.")
        session, actions = await self.meeting(agent), self.state.actions
        if session.status.terminal:
            raise Refused("That meeting has ended")
        asker = Asker(agent.id, agent.name, session.id)
        try:
            return await (actions.draft_issue if kind == "issue" else actions.draft_message)(asker, **values)
        except Rejected as error:
            raise Refused(str(error)) from None

    def sees(self, agent: Profile, event: Event) -> bool:
        session = self.state.probe.sessions.get(event.meeting_id) if self.state.probe else None
        if session is None or agent.id not in session.agents:
            return False
        return event.type not in ("turn.updated", "action.updated", "message.added") or event.data["agent"] == agent.id

    def refresh(self, agent: Profile) -> None:
        """Apply a policy change to the meeting in progress."""
        if self.live and (remote := self.live.agents.get(agent.id)):
            remote.profile = agent
            allowed = first_status(agent.risk, agent.visibility)
            if not agent.allows("request_to_speak") or allowed != "queued":
                self.state.floor.drop_turns(self.live, {"queued"}, agent_id=agent.id)


def refusal(error: Exception) -> str:
    return error.detail if isinstance(error, HTTPException) else str(error)
