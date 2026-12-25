"""Outside tools the assistant can look things up with: Composio for connected apps, Treg for web search.

Looking things up uses a Composio session with only read-only tools, and Composio enforces that on its side. Anything
that changes something is only drafted here. See `features/actions`.
"""

import json
from collections.abc import Awaitable, Callable

import httpx

from openmeet_api.core.ai import explain
from openmeet_api.core.credentials import CredentialStore


COMPOSIO = "https://backend.composio.dev/api/v3.1"
COMPOSIO_USER = "openmeet"  # One workspace, so one Composio user owns the connected accounts.
TREG_SEARCH = "https://treg.to/call/treg.web.search"
MAX_RESULT = 6000
APPS = {
    "gmail": "Gmail", "googlecalendar": "Google Calendar", "googledrive": "Google Drive", "slack": "Slack",
    "notion": "Notion", "github": "GitHub", "linear": "Linear", "jira": "Jira",
}


def function(name: str, description: str, properties: dict) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": list(properties),
    }}}


WEB_SEARCH = function(
    "web_search", "Search the live web for current facts or news.", {"query": {"type": "string"}})
FIND_APP_TOOLS = function(
    "find_app_tools", "Find a read-only tool in the connected apps for one task. Call this before use_app_tool.",
    {"task": {"type": "string", "description": "For example: find today's emails about the launch"}})
USE_APP_TOOL = function(
    "use_app_tool", "Run a tool returned by find_app_tools.",
    {"name": {"type": "string"},
     "arguments_json": {"type": "string", "description": "A JSON object matching the tool's input schema"}})


class Connectors:
    def __init__(self, client: httpx.AsyncClient, keys: CredentialStore):
        self.client = client
        self.keys = keys
        self._sessions: dict[tuple, str] = {}

    @property
    def apps(self) -> list[str]:
        return [app for app in self.keys.saved.composio_apps.split(",") if app in APPS]

    def available(self, *, in_meeting: bool) -> dict[str, bool]:
        saved = self.keys.saved
        return {
            "treg": bool(saved.treg_key) and (saved.treg_in_meetings or not in_meeting),
            "composio": bool(saved.composio_key and self.apps) and (saved.composio_in_meetings or not in_meeting),
        }

    @property
    def places(self) -> dict[str, str]:
        """Where new work goes, for each app the operator set up for it."""
        saved = self.keys.saved
        places = {"linear": saved.linear_team, "jira": saved.jira_project, "github": saved.github_repo,
                  "slack": saved.slack_channel}
        return {app: place for app, place in places.items() if place and saved.composio_key and app in self.apps}

    async def _composio(self, method: str, path: str, **options) -> dict:
        response = await self.client.request(
            method, f"{COMPOSIO}{path}", headers={"x-api-key": self.keys.saved.composio_key}, timeout=20, **options)
        if response.status_code == 404:
            self._sessions.clear()  # It may have expired, so the next request starts another.
        response.raise_for_status()
        return response.json()

    async def _open(self, limits: dict) -> str:
        key = (self.keys.saved.composio_key, json.dumps(limits))
        if key not in self._sessions:
            created = await self._composio("POST", "/tool_router/session", json={
                "user_id": COMPOSIO_USER, **limits,
                "manage_connections": {"enable": False},
                "workbench": {"enable": False},
                "proxy_execute": {"enable": False},
            })
            self._sessions[key] = created["session_id"]
        return self._sessions[key]

    async def session(self) -> str:
        return await self._open({
            "toolkits": {"enable": self.apps},
            "tags": {"enable": ["readOnlyHint"], "disable": ["createHint", "updateHint", "destructiveHint"]},
            # An email or document may try to give the assistant orders. Composio screens each result for that.
            "hooks": [{"type": "after_execute", "id": "injection", "applies_to": "all",
                       "handler": {"type": "prompt_injection_check", "action": "block"}}],
        })

    async def write_session(self, app: str, tools: list[str]) -> str:
        """Can run only these tools, whatever it is asked to do."""
        return await self._open({"toolkits": {"enable": [app]}, "tools": {app: {"enable": tools}}})

    async def execute(self, session: str, tool: str, arguments: dict) -> dict:
        return await self._composio(
            "POST", f"/tool_router/session/{session}/execute", json={"tool_slug": tool, "arguments": arguments})

    async def connected(self) -> dict[str, bool]:
        """Which of the chosen apps have an account linked."""
        if not self.apps:
            return {}
        listed = await self._composio(
            "GET", f"/tool_router/session/{await self.session()}/toolkits", params={"limit": 50})
        active = {item["slug"] for item in listed["items"]
                  if (item.get("connected_account") or {}).get("status") == "ACTIVE" or item.get("is_no_auth")}
        return {app: app in active for app in self.apps}

    async def link(self, app: str, callback_url: str) -> str:
        result = await self._composio(
            "POST", f"/tool_router/session/{await self.session()}/link",
            json={"toolkit": app, "callback_url": callback_url})
        return result["redirect_url"]

    async def check(self, provider: str, key: str) -> None:
        if provider == "treg":
            await self._search("OpenMeet", key)
            return
        response = await self.client.get(
            f"{COMPOSIO}/toolkits", params={"limit": 1}, headers={"x-api-key": key}, timeout=15)
        response.raise_for_status()

    async def _search(self, query: str, key: str) -> list:
        response = await self.client.post(
            TREG_SEARCH, headers={"X-Treg-Token": key, "X-Treg-Route-Max-Cost": "0.01"},
            json={"q": query[:400], "limit": 5, "contents": True}, timeout=20)
        response.raise_for_status()
        return (response.json().get("output") or {}).get("results") or []

    async def _schema(self, slug: str, found: dict) -> dict:
        if found.get("hasFullSchema", True) and found.get("input_schema"):
            return found["input_schema"]
        return (await self._composio("GET", f"/tools/{slug}")).get("input_parameters", {})


class HandOver(Exception):
    """An outside agent in the call should do this instead."""

    def __init__(self, agent_id: str):
        self.agent_id = agent_id


class Toolbox:
    """The tools for one answer. It only runs app tools that it has itself looked up."""

    def __init__(self, connectors: Connectors, *, in_meeting: bool, web: bool = True):
        self.connectors = connectors
        self.in_meeting = in_meeting
        self.private = False  # The answer drew on something only its owner may see.
        self.drafts = False  # It can prepare changes for the operator to approve.
        self.hands_over = False
        self.delegates = False  # It can give longer work to agents of its own.
        self.tokens = 0  # Used so far, across every round.
        self.definitions: list[dict] = []
        self._handlers: dict[str, Callable[..., Awaitable]] = {}
        self._groups: dict[str, str] = {}
        available = connectors.available(in_meeting=in_meeting)
        if available["treg"] and web:
            self.add(WEB_SEARCH, self._web_search, "web")
        if available["composio"]:
            self.add(FIND_APP_TOOLS, self._find_app_tools, "apps")
            self.add(USE_APP_TOOL, self._use_app_tool, "apps")
        self.found: dict[str, str] = {}
        self.used: list[str] = []  # Shown to people as the source of the answer.

    def add(self, definition: dict, handler: Callable[..., Awaitable], group: str = "") -> None:
        name = definition["function"]["name"]
        self.definitions.append(definition)
        self._handlers[name], self._groups[name] = handler, group

    @property
    def groups(self) -> set[str]:
        """The kinds of tools it has, as the operator picks them for a specialist."""
        return {group for group in self._groups.values() if group}

    def limit(self, allowed: set[str]) -> None:
        """Drop every tool that is not of an allowed kind."""
        for name in [name for name, group in self._groups.items() if group not in allowed]:
            del self._handlers[name], self._groups[name]
        self.definitions = [item for item in self.definitions if item["function"]["name"] in self._handlers]

    def has(self, name: str) -> bool:
        return name in self._handlers

    async def run(self, name: str, arguments: str) -> str:
        try:
            values = json.loads(arguments or "{}")
            if name not in self._handlers or not isinstance(values, dict):
                raise ValueError("That tool is not available")
            result = await self._handlers[name](**values)
        except HandOver:
            raise
        except TypeError:
            result = {"error": "Wrong arguments for this tool"}
        except Exception as error:  # The model reads the reason and can recover or say so.
            result = {"error": explain(error)}
        return json.dumps(result, ensure_ascii=False, default=str)[:MAX_RESULT]

    def use(self, label: str) -> None:
        if label not in self.used:
            self.used.append(label)

    async def _web_search(self, query: str) -> list:
        results = await self.connectors._search(query, self.connectors.keys.saved.treg_key)
        self.use("Web search")
        return results

    async def _find_app_tools(self, task: str) -> list | dict:
        session = await self.connectors.session()
        found = await self.connectors._composio(
            "POST", f"/tool_router/session/{session}/search", json={"queries": [{"use_case": task[:500]}]})
        missing = [item["toolkit"] for item in found.get("toolkit_connection_statuses", [])
                   if not item["has_active_connection"]]
        schemas = found.get("tool_schemas", {})
        primary = [slug for item in found.get("results", []) for slug in item.get("primary_tool_slugs", [])]
        tools = []
        for slug in [slug for slug in primary if slug in schemas][:3]:
            item = schemas[slug]
            if item["toolkit"] in missing or item["toolkit"] not in self.connectors.apps:
                continue
            self.found[slug] = item["toolkit"]
            tools.append({"name": slug, "description": item.get("description", "")[:300],
                          "input_schema": await self.connectors._schema(slug, item)})
        if not tools:
            return {"error": "No connected app can do this", "accounts_not_connected": missing}
        return {"today": found.get("time_info", {}).get("current_time_utc"), "tools": tools}

    async def _use_app_tool(self, name: str, arguments_json: str) -> dict:
        if name not in self.found:
            raise ValueError("Look the tool up with find_app_tools first")
        arguments = json.loads(arguments_json or "{}")
        # Set before the call, because even an empty or failed result says something about the account.
        self.private |= self.in_meeting and not self.connectors.keys.saved.composio_everyone
        result = await self.connectors.execute(await self.connectors.session(), name, arguments)
        if result.get("result_type") != "completed":
            return {"error": result.get("error") or result.get("message") or "The app did not complete the request"}
        self.use(APPS[self.found[name]])
        return result["data"]
