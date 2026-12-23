"""The few changes OpenMeet can make in connected apps. Only `features/actions` calls this, after an approval."""

import re
from collections import deque
from dataclasses import dataclass
from uuid import UUID

import httpx

from openmeet_api.core.ai import explain
from openmeet_api.features.connectors.tools import APPS, Connectors


# Each app's Composio session is limited to these, on Composio's side.
TOOLS = {
    "linear": ["LINEAR_CREATE_LINEAR_ISSUE", "LINEAR_LIST_LINEAR_TEAMS", "LINEAR_LIST_LINEAR_USERS"],
    "jira": ["JIRA_CREATE_ISSUE"],
    "github": ["GITHUB_CREATE_AN_ISSUE"],
    "slack": ["SLACK_SEND_MESSAGE", "SLACK_OPEN_DM"],
}
ISSUE_APPS = ("linear", "jira", "github")
SLACK_MEMBER = re.compile(r"[UW][A-Z0-9]{6,}")


class Failed(Exception):
    """Nothing was changed. The message is shown to the operator."""


class Unconfirmed(Exception):
    """The request was sent, but the outcome is unknown. Trying again could do it twice."""


@dataclass(frozen=True)
class Done:
    result: str = ""  # Such as ENG-42. Short enough to say.
    link: str = ""


def _objects(data):
    """Every object in a result, outermost first. Composio wraps each app's own reply in its own way."""
    waiting = deque([data])
    while waiting:
        item = waiting.popleft()
        if isinstance(item, dict):
            yield item
            waiting.extend(item.values())
        elif isinstance(item, list):
            waiting.extend(item)


def _first(data, *names: str) -> str:
    for name in names:
        for item in _objects(data):
            if isinstance(value := item.get(name), (str, int)) and value:
                return str(value)
    return ""


def _rows(data, *needed: str) -> list[dict]:
    """The outermost list whose items have these fields."""
    for item in _objects(data):
        for value in item.values():
            if isinstance(value, list) and (rows := [
                    row for row in value if isinstance(row, dict) and all(row.get(name) for name in needed)]):
                return rows
    return []


def _link(data, *names: str) -> str:
    link = _first(data, *names)
    return link if link.startswith("https://") else ""


async def _run(connectors: Connectors, app: str, tool: str, arguments: dict) -> dict:
    try:
        session = await connectors.write_session(app, TOOLS[app])
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise Failed(f"Composio is not available. {explain(error)}") from None
    try:
        result = await connectors.execute(session, tool, arguments)
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        raise Failed(explain(error)) from None
    except httpx.HTTPStatusError as error:
        if error.response.status_code < 500 and error.response.status_code != 408:
            raise Failed(explain(error)) from None
        raise Unconfirmed(explain(error)) from None
    except (httpx.HTTPError, ValueError) as error:
        raise Unconfirmed(explain(error)) from None
    kind = result.get("result_type")
    if kind == "completed":
        return result.get("data") or {}
    reason = str(result.get("error") or result.get("message") or f"{APPS[app]} did not accept this")[:300]
    # A result can also be withheld after the tool has run, which its log ID gives away.
    raise Unconfirmed(reason) if kind == "blocked" and result.get("log_id") else Failed(reason)


async def _linear_id(connectors: Connectors, tool: str, wanted: str, fields: tuple[str, ...], what: str) -> str:
    """Linear wants IDs, and people know names."""
    try:
        return str(UUID(wanted))
    except ValueError:
        pass
    try:
        rows = _rows(await _run(connectors, "linear", tool, {"first": 250}), "id", fields[0])
    except Unconfirmed as error:  # Only a lookup, so nothing was changed.
        raise Failed(str(error)) from None
    # ponytail: first 250 only. Follow the cursor if a workspace has more.
    found = {row["id"] for row in rows
             if wanted.casefold() in {str(row.get(field) or "").casefold() for field in fields}}
    if len(found) != 1:
        raise Failed(f"Linear has {'no' if not found else 'more than one'} {what} called {wanted}")
    return found.pop()


async def create_issue(
    connectors: Connectors, app: str, *, place: str, title: str, description: str, assignee: str, type: str,
) -> Done:
    if app == "linear":
        team = await _linear_id(connectors, "LINEAR_LIST_LINEAR_TEAMS", place, ("name", "key"), "team")
        values = {"team_id": team, "title": title, "description": description}
        if assignee:
            values["assignee_id"] = await _linear_id(
                connectors, "LINEAR_LIST_LINEAR_USERS", assignee, ("email", "name"), "person")
        data = await _run(connectors, app, "LINEAR_CREATE_LINEAR_ISSUE", values)
        link = _link(data, "url", "issue_url")
        key = re.search(r"/issue/([A-Za-z0-9]+-\d+)", link)
        return Done(_first(data, "identifier") or (key[1] if key else ""), link)
    if app == "jira":
        values = {"project_key": place, "summary": title, "issue_type": type or "Task", "description": description}
        if assignee:
            values["assignee_name"] = assignee
        data = await _run(connectors, app, "JIRA_CREATE_ISSUE", values)
        return Done(_first(data, "key", "issue_key"), _link(data, "browse_url", "url"))
    owner, slash, repo = place.partition("/")
    if not (owner and slash and repo) or "/" in repo:
        raise Failed("Enter the repository as owner/name")
    values = {"owner": owner, "repo": repo, "title": title, "body": description}
    if assignee:
        values["assignees"] = [assignee]
    data = await _run(connectors, app, "GITHUB_CREATE_AN_ISSUE", values)
    number = _first(data, "number")
    return Done(f"#{number}" if number else "", _link(data, "html_url"))


async def send_message(connectors: Connectors, *, to: str, text: str) -> Done:
    channel = to.removeprefix("#")
    if SLACK_MEMBER.fullmatch(to):
        try:
            opened = await _run(connectors, "slack", "SLACK_OPEN_DM", {"users": to})
        except Unconfirmed as error:  # An empty conversation at most. No message was sent.
            raise Failed(str(error)) from None
        channel = next((str(item["id"]) for item in _objects(opened)
                        if str(item.get("id") or "").startswith(("D", "G", "C"))), "")
        if not channel:
            raise Failed("Slack did not open a conversation with that person")
    data = await _run(connectors, "slack", "SLACK_SEND_MESSAGE", {"channel": channel, "markdown_text": text})
    return Done("", _link(data, "permalink"))
