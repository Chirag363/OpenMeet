"""Whether a ticket or pull request is finished. This only reads, through the session that cannot change anything."""

import re
from dataclasses import dataclass

import httpx

from openmeet_api.core.ai import explain
from openmeet_api.features.connectors.tools import APPS, Connectors
from openmeet_api.features.connectors.writes import Failed, _objects


LINKS = {
    "github": re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/(?:issues|pull)/(\d+)(?:[/?#]|$)"),
    "linear": re.compile(r"https://linear\.app/[\w-]+/issue/([A-Za-z0-9]+-\d+)(?:[/?#]|$)"),
    "jira": re.compile(r"https://[\w.-]+/browse/([A-Za-z][A-Za-z0-9_]*-\d+)(?:[/?#]|$)"),
}
KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]*-\d+")
# For when an app does not say what kind of state it is.
FINISHED = {"done", "completed", "closed", "merged", "released", "resolved"}
# Closed, but nobody did it.
GIVEN_UP = {"canceled", "cancelled", "duplicate", "not_planned", "won't do", "won't fix", "declined", "cannot reproduce"}


@dataclass(frozen=True)
class Ticket:
    app: str
    where: tuple[str, ...]  # Its key, or the owner, repository, and number on GitHub.

    @property
    def name(self) -> str:
        return f"#{self.where[2]}" if self.app == "github" else self.where[0]


@dataclass(frozen=True)
class Progress:
    finished: bool
    note: str


def ticket(link: str, app: str | None = None, key: str = "") -> Ticket | None:
    """The ticket behind a link, or behind the key that an app gave when it was made."""
    for name, pattern in LINKS.items():
        if found := pattern.match(link):
            return Ticket(name, found.groups())
    return Ticket(app, (key,)) if app in ("linear", "jira") and KEY.fullmatch(key) else None


def _named(value) -> str:
    return str(value.get("name") or "") if isinstance(value, dict) else ""


async def progress(connectors: Connectors, item: Ticket) -> Progress:
    """Raises Failed with a reason that the operator can read."""
    linked = bool(connectors.keys.saved.composio_key) and item.app in connectors.apps
    if item.app == "github":
        owner, repo, number = item.where
        if linked:
            data = await _read(connectors, item, "GITHUB_GET_AN_ISSUE", {
                "owner": owner, "repo": repo, "issue_number": int(number)})
        else:  # A public repository needs no account.
            data = await _public(connectors, f"https://api.github.com/repos/{owner}/{repo}/issues/{number}")
        found = _find(item, data, "state")
        pull = found.get("pull_request")
        name = f"{'Pull request ' if pull else ''}{item.name}"
        if isinstance(pull, dict) and pull.get("merged_at"):
            return Progress(True, f"{name} was merged")
        if found["state"] != "closed":
            return Progress(False, f"{name} is open")
        if pull or found.get("state_reason") in GIVEN_UP:
            return Progress(False, f"{name} was closed without {'merging it' if pull else 'doing it'}")
        return Progress(True, f"{name} was closed")
    if not linked:
        raise Failed(f"Connect {APPS[item.app]} under Connectors to follow this")
    if item.app == "linear":
        found = _find(item, await _read(connectors, item, "LINEAR_GET_LINEAR_ISSUE", {"issue_id": item.where[0]}), "state")
        state, name = found["state"], _named(found["state"]) or str(found["state"])
        kind = str(state.get("type") or "") if isinstance(state, dict) else ""
        return _said(item, name, kind == "completed" if kind else name.casefold() in FINISHED, name, kind)
    data = await _read(connectors, item, "JIRA_GET_ISSUE", {
        "issue_id_or_key": item.where[0], "fields": ["status", "resolution"]})
    found = _find(item, data, "status")
    status, name = found["status"], _named(found["status"]) or str(found["status"])
    category = status.get("statusCategory") if isinstance(status, dict) else None
    done = category.get("key") == "done" if isinstance(category, dict) else name.casefold() in FINISHED
    return _said(item, name, done, name, _named(found.get("resolution")))


def _said(item: Ticket, name: str, finished: bool, *reasons: str) -> Progress:
    given_up = any(reason.casefold() in GIVEN_UP for reason in reasons)
    return Progress(finished and not given_up, f"{item.name} is {name}"[:200])


def _find(item: Ticket, data: dict, field: str) -> dict:
    if found := next((value for value in _objects(data) if value.get(field)), None):
        return found
    raise Failed(f"{APPS[item.app]} did not find {item.name}")


async def _read(connectors: Connectors, item: Ticket, tool: str, arguments: dict) -> dict:
    try:
        result = await connectors.execute(await connectors.session(), tool, arguments)
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise Failed(f"Could not ask {APPS[item.app]}. {explain(error)}") from None
    if result.get("result_type") != "completed":
        raise Failed(f"{APPS[item.app]} did not answer. {result.get('error') or result.get('message') or ''}"[:300].strip())
    return result.get("data") or {}


async def _public(connectors: Connectors, url: str) -> dict:
    try:
        response = await connectors.client.get(url, timeout=15, follow_redirects=True)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as error:
        if error.response.status_code in (401, 403, 404):
            raise Failed("GitHub did not show this. If the repository is private, connect GitHub under Connectors") from None
        raise Failed(f"Could not ask GitHub. {explain(error)}") from None
    except (httpx.HTTPError, ValueError) as error:
        raise Failed(f"Could not ask GitHub. {explain(error)}") from None
