"""Anything that changes something outside OpenMeet.

An agent can only draft an action. Running one takes the operator's approval in the signed-in console, and what runs is
exactly what they saw there. A name in the call proves nothing, so nobody can approve by speaking.
"""

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from openmeet_api.features.actions.store import ActionStore, PeopleStore, TooMany
from openmeet_api.features.connectors.servers import ToolServers
from openmeet_api.features.connectors.tools import APPS, Connectors
from openmeet_api.features.connectors.writes import (
    ISSUE_APPS, SLACK_MEMBER, Done, Failed, Unconfirmed, create_issue, send_message,
)
from openmeet_api.harness import EventBus


logger = logging.getLogger("openmeet.actions")
ACCOUNT = {"linear": "email", "jira": "email", "github": "github", "slack": "slack"}  # Which field finds a person.


def _text(maximum: int, minimum: int = 0):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=minimum, max_length=maximum)]


class Issue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    place: _text(200, 1)
    title: _text(250, 1)
    description: _text(10_000) = ""
    assignee: _text(200) = ""
    type: _text(60) = ""


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to: _text(200, 1)
    text: _text(4000, 1)


FORMS: dict[str, type[BaseModel]] = {"issue": Issue, "message": Message}


class Rejected(Exception):
    """The draft or approval was not accepted. The message is shown to whoever asked."""


@dataclass(frozen=True)
class Asker:
    """Who drafts an action, and where."""

    agent_id: str
    agent: str
    meeting_id: UUID | None = None
    question: str | None = None
    task_id: UUID | None = None


def _checked(kind: str, values: dict) -> dict:
    try:
        return FORMS[kind](**values).model_dump()
    except ValidationError as error:
        problem = error.errors()[0]
        raise Rejected(f"Check the {problem['loc'][0]}. {problem['msg']}") from None


class Actions:
    def __init__(self, store: ActionStore, people: PeopleStore, servers: ToolServers, connectors: Connectors,
                 bus: EventBus, tell: Callable[[UUID, str], Awaitable[None]]):
        self.store = store
        self.people = people
        self.servers = servers
        self.connectors = connectors
        self.bus = bus
        self.tell = tell  # Says something in the meeting, if it is still going on.

    @property
    def trackers(self) -> list[str]:
        """Where issues can be filed. The first is the usual one."""
        return [app for app in ISSUE_APPS if app in self.connectors.places]

    @property
    def can_message(self) -> bool:
        return "slack" in self.connectors.places

    async def _person(self, app: str, spoken: str) -> tuple[str, str]:
        """Their account in an app, and a note for the operator."""
        found = await self.people.find(spoken)
        if len(found) > 1:
            return "", f"More than one person is called {spoken}."
        if not found:
            return "", f"{spoken} is not in your team list."
        account = found[0][ACCOUNT[app]]
        if not account:
            return "", f"{found[0]['name']} has no {APPS[app]} account in your team list."
        return account, f"For {found[0]['name']}."

    async def draft_issue(self, asker: Asker, title: str, description: str = "", assignee: str = "",
                          app: str = "") -> dict:
        if not self.trackers:
            raise Rejected("No issue tracker is set up for this")
        app = app or self.trackers[0]
        if app not in self.trackers:
            raise Rejected(f"Choose one of {', '.join(self.trackers)}")
        account, note = await self._person(app, assignee) if assignee.strip() else ("", "")
        if note and not account:
            note += " Nobody is assigned."
        return await self._draft(asker, "issue", app, {
            "place": self.connectors.places[app], "title": title, "description": description, "assignee": account,
            "type": (self.connectors.keys.saved.jira_issue_type or "Task") if app == "jira" else "",
        }, note)

    async def draft_message(self, asker: Asker, text: str, to: str = "") -> dict:
        if not self.can_message:
            raise Rejected("Slack is not set up for this")
        to, note = to.strip() or self.connectors.places["slack"], ""
        if not to.startswith("#") and to != self.connectors.places["slack"]:
            account, note = await self._person("slack", to)
            to, note = (account, note) if account else (to, f"{note} Check where this goes.")
        return await self._draft(asker, "message", "slack", {"to": to, "text": text}, note)

    async def draft_tool(self, asker: Asker, server: str, tool: str, arguments: dict) -> dict:
        fields = {"tool": tool, "arguments": json.dumps(arguments, ensure_ascii=False, indent=2)}
        if len(fields["arguments"]) > 10_000:
            raise Rejected("That is too long")
        return await self._save(asker, "tool", server, fields, "")

    async def _draft(self, asker: Asker, kind: str, app: str, values: dict, note: str) -> dict:
        return await self._save(asker, kind, app, _checked(kind, values), note)

    async def _save(self, asker: Asker, kind: str, app: str, fields: dict, note: str) -> dict:
        try:
            action, new = await self.store.add(
                meeting_id=asker.meeting_id, agent_id=asker.agent_id, agent=asker.agent, question=asker.question,
                kind=kind, app=app, fields=fields, note=note, task_id=asker.task_id)
        except TooMany:
            raise Rejected("Too many drafts are already waiting for approval") from None
        if new:
            self._announce(action)
        return action

    def _announce(self, action: dict) -> None:
        self.bus.publish("action.updated", action["meeting_id"], action_id=str(action["id"]),
                         agent=action["agent_id"], status=action["status"])

    async def reject(self, action_id: UUID) -> dict:
        action = await self.store.get(action_id)
        action = action and await self.store.claim(action_id, "rejected", action["fields"])
        if not action:
            raise Rejected("This is no longer waiting")
        self._announce(action)
        return action

    async def approve(self, action_id: UUID, fields: dict | None) -> dict:
        """Run it with what the operator had on screen, which they may have edited."""
        action = await self.store.get(action_id)
        if not action:
            raise Rejected("This is no longer waiting")
        if action["kind"] != "tool" and fields is not None:
            fields = _checked(action["kind"], fields)
        else:
            fields = action["fields"]
        action = await self.store.claim(action_id, "running", fields)
        if not action:
            raise Rejected("This is no longer waiting")
        self._announce(action)
        try:
            done, status = await self._run(action), "done"
        except Failed as error:
            done, status = Done(str(error)), "failed"
        except Unconfirmed as error:
            done, status = Done(f"It may have gone through, so check before trying again. {error}"), "unconfirmed"
        except Exception as error:
            logger.exception("An action ended unexpectedly")
            done, status = Done(f"Check before trying again. {type(error).__name__}"), "unconfirmed"
        logger.info(json.dumps({"event": "action", "action": str(action_id), "app": action["app"], "status": status}))
        # The meeting may have been deleted meanwhile, and the action with it.
        action = await self.store.finish(action_id, status, done.result[:500], done.link[:500]) or action | {
            "status": status, "result": done.result[:500], "link": done.link[:500]}
        self._announce(action)
        if status == "done" and action["meeting_id"] and action["agent_id"] == "openmeet":
            try:
                await self.tell(action["meeting_id"], _said(action))
            except DatabaseError as error:  # The work is done either way.
                logger.warning("Could not say that an action finished (%s)", type(error).__name__)
        return action

    async def _run(self, action: dict) -> Done:
        app, fields = action["app"], action["fields"]
        if action["kind"] == "tool":
            text = await self.servers.call(
                app, fields["tool"], json.loads(fields["arguments"]), effect="sensitive_write")
            return Done(text)
        if app not in self.connectors.places:
            raise Failed(f"{APPS[app]} is no longer set up for this")
        if action["kind"] == "message":
            return await send_message(self.connectors, **fields)
        return await create_issue(self.connectors, app, **fields)


def _said(action: dict) -> str:
    """Said aloud, so no titles or text. Those may have been edited since they were discussed."""
    if action["kind"] == "issue":
        name = action["result"].lstrip("#")
        return f"That's done. I created {f'issue {name}' if name else 'the issue'} in {APPS[action['app']]}."
    if action["kind"] == "message":
        where = "" if SLACK_MEMBER.fullmatch(action["fields"]["to"]) else " in Slack"
        return f"That's done. The message is sent{where}."
    return "That's done."
