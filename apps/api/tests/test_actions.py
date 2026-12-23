"""Changes in other apps: only drafted by agents, run once, and only as the operator approved them."""

import asyncio
import json
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
import uvicorn
from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from openmeet_api.core import net
from openmeet_api.core.credentials import ProviderKeys
from openmeet_api.features.agent.assistant import Assistant
from openmeet_api.features.connectors.writes import TOOLS, Done, Failed, Unconfirmed, create_issue, send_message
from openmeet_api.features.connectors.tools import Connectors
from test_connectors import call as tool_call, run, store
from test_gateway import LINK, Call, start
from test_transport import OPERATOR, SETTINGS


TEAM, PRIYA = str(uuid4()), str(uuid4())
READY = {"composio_key": "c", "composio_apps": "linear,jira,github,slack", "linear_team": "Engineering",
         "slack_channel": "#general"}


class World:
    """The AI provider and Composio. `says` is what the model does next, and `ran` is what reached an app."""

    def __init__(self):
        self.says, self.asked, self.ran, self.sessions = [], [], [], []
        self.reply = lambda tool: httpx.Response(200, json={"result_type": "completed", "data": {"response_data": {
            "id": "x", "url": "https://linear.app/acme/issue/ENG-42/fix-login"}}})

    def __call__(self, request):
        body = json.loads(request.content)
        if request.url.path.endswith("/chat/completions"):
            self.asked.append(body)
            return httpx.Response(200, json=self.says.pop(0))
        if request.url.path.endswith("/session"):
            self.sessions.append(body)
            return httpx.Response(201, json={"session_id": "s1"})
        tool = body["tool_slug"]
        if tool == "LINEAR_LIST_LINEAR_TEAMS":
            return httpx.Response(200, json={"result_type": "completed", "data": {"items": [
                {"id": TEAM, "name": "Engineering", "key": "ENG", "members": [{"id": PRIYA, "name": "Engineering"}]},
                {"id": str(uuid4()), "name": "Design", "key": "DES"}]}})
        if tool == "LINEAR_LIST_LINEAR_USERS":
            return httpx.Response(200, json={"result_type": "completed", "data": {"users": [
                {"id": PRIYA, "name": "Priya Shah", "email": "priya@acme.example"}]}})
        self.ran.append((tool, body["arguments"]))
        return self.reply(tool)


def said(text):
    return {"choices": [{"message": {"content": text}}]}


@pytest.fixture
def world():
    return World()


@pytest.fixture
def call(db, monkeypatch, world, tmp_path):
    monkeypatch.setenv("OPENMEET_CREDENTIALS_FILE", str(tmp_path / "keys"))
    client, provider, spoken = start(monkeypatch, db)
    with client:
        state = client.app.state
        state.credentials.cipher = store(tmp_path / "other").cipher
        state.credentials.saved = ProviderKeys(gemini_key="k", chat_provider="gemini", **READY)
        fake = httpx.AsyncClient(transport=httpx.MockTransport(world))
        state.http = state.connectors.client = fake
        state.floor.agent = Assistant(fake, state.credentials, state.connectors, None, state.actions)
        yield Call(client, provider, spoken)


def join(call):
    call.client.put(f"/transport/sessions/{uuid4()}", json={"meeting_url": LINK}, headers=OPERATOR)
    call.listen()


def actions(call):
    return call.client.get("/transport/actions", headers=OPERATOR).json()


def approve(call, action, **changes):
    return call.client.post(f"/transport/actions/{action['id']}/approve", headers=OPERATOR,
                            json={"fields": action["fields"] | changes})


def ticket(**values):
    return tool_call("create_issue", **{"app": "linear", "title": "Fix login", "description": "It loops.",
                                        "assignee": "Priya"} | values)


def test_a_ticket_is_created_once_after_one_approval(call, world):
    call.client.post("/transport/people", headers=OPERATOR,
                     json={"name": "Priya Shah", "email": "priya@acme.example"})
    join(call)
    call.say("The login page loops on Safari. Priya can take it.")
    world.says = [ticket(), said("I drafted a ticket for that. It is waiting for approval.")]
    call.say("OpenMeet, file a ticket for that.")
    assert call.play(1) == "I drafted a ticket for that. It is waiting for approval."

    result = json.loads(world.asked[1]["messages"][-1]["content"])
    assert "Nothing has happened yet" in result["status"]
    assert "draft it with the matching tool" in world.asked[0]["messages"][0]["content"]
    assert "Priya Shah" in json.dumps(world.asked[0]["tools"]) and "priya@" not in json.dumps(world.asked)
    action, = actions(call)
    assert world.ran == [] and action["status"] == "awaiting_approval"
    assert action["fields"] == {"place": "Engineering", "title": "Fix login", "description": "It loops.",
                                "assignee": "priya@acme.example", "type": ""}
    assert (action["note"], action["question"]) == ("For Priya Shah.", "file a ticket for that.")

    # Only the operator can approve, and what runs is what was on their screen.
    path = f"/transport/actions/{action['id']}/approve"
    assert call.client.post(path, json={}).status_code == 401
    assert approve(call, action, title="").status_code == 409 and world.ran == []
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda _: approve(call, action, title="Fix the Safari login loop"), range(4)))
    assert sorted(reply.status_code for reply in replies) == [200, 409, 409, 409]
    assert world.ran == [("LINEAR_CREATE_LINEAR_ISSUE", {
        "team_id": TEAM, "title": "Fix the Safari login loop", "description": "It loops.", "assignee_id": PRIYA})]
    action, = actions(call)
    assert (action["status"], action["result"]) == ("done", "ENG-42")
    assert action["link"] == "https://linear.app/acme/issue/ENG-42/fix-login"
    assert call.play(1) == "That's done. I created issue ENG-42 in Linear."
    assert call.client.post(f"/transport/actions/{action['id']}/reject", headers=OPERATOR).status_code == 409


def test_asking_twice_makes_one_draft_and_rejecting_runs_nothing(call, world):
    join(call)
    for _ in range(2):
        world.says = [ticket(), said("Drafted.")]
        call.say("OpenMeet, file a ticket for that.")
        call.play(1)
    action, = actions(call)
    assert "not in your team list" in action["note"] and action["fields"]["assignee"] == ""
    rejected = call.client.post(f"/transport/actions/{action['id']}/reject", headers=OPERATOR).json()
    assert rejected["status"] == "rejected" and approve(call, action).status_code == 409
    assert world.ran == [] and len(call.spoken) == 2


def test_an_unknown_outcome_is_not_reported_as_a_failure(call, world, db):
    world.says = [ticket(assignee=""), said("Drafted.")]
    call.client.post("/transport/connectors/ask", headers=OPERATOR, json={"question": "File a ticket"})
    action, = actions(call)
    assert action["meeting_id"] is None  # Works without a meeting, and then nothing is said.

    def time_out(tool):
        raise httpx.ReadTimeout("slow")

    world.reply, works = time_out, world.reply
    ended = approve(call, action).json()
    assert ended["status"] == "unconfirmed" and "check before trying again" in ended["result"]
    world.reply = lambda tool: httpx.Response(200, json={"result_type": "failed", "error": "No access"})
    assert (approve(call, action).json()["status"], len(world.ran)) == ("failed", 2)
    world.reply = works
    assert approve(call, action).json()["status"] == "done" and call.spoken == []

    async def interrupted():
        async with db.transaction() as conn:
            await conn.execute("UPDATE actions SET status = 'running'")
        await call.client.app.state.actions.store.recover()

    asyncio.run(interrupted())
    assert actions(call)[0]["status"] == "unconfirmed"


def test_names_are_matched_to_accounts(call, world):
    for person in ({"name": "Sam Lee", "aliases": "Sammy", "slack": "U0123456"}, {"name": "Sam Fox"}):
        assert call.client.post("/transport/people", headers=OPERATOR, json=person).status_code == 201
    assert call.client.post("/transport/people", headers=OPERATOR, json={"name": "sam lee"}).status_code == 409

    def draft(to):
        world.says = [tool_call("send_message", to=to, text="Ship it"), said("Drafted.")]
        call.client.post("/transport/connectors/ask", headers=OPERATOR, json={"question": f"Tell {to}"})
        return max(actions(call), key=lambda item: item["created_at"])

    assert (draft("sammy")["fields"]["to"], draft("")["fields"]["to"]) == ("U0123456", "#general")
    assert "More than one person" in draft("Sam")["note"]
    assert "no Slack account" in draft("Sam Fox")["note"]
    assert "not in your team list" in draft("Zoe")["note"]


def test_work_goes_to_an_agent_that_is_there_and_takes_it(call, world):
    agent_id, token = call.add("OpenDual", "sensitive_write")
    join(call)
    call.tool(token, "join_meeting", meeting_url=LINK)
    world.says = [tool_call("hand_over", agent="OpenDual")]
    call.say("OpenMeet, file a ticket for that.")
    asked = call.tool(token, "wait_for_question", seconds=3)
    assert asked["question"] == "file a ticket for that."
    offered = {item["function"]["name"] for item in world.asked[0]["tools"]}
    assert "hand_over" in offered and "create_issue" not in offered
    call.tool(token, "request_to_speak", text="Filed.", question_id=asked["question_id"])
    assert call.play(1) == "OpenDual. Filed." and actions(call) == []

    call.client.put(f"/transport/agents/{agent_id}", headers=OPERATOR, json={
        "name": "OpenDual", "risk": "sensitive_write", "visibility": "call_shareable", "takes_tasks": False})
    world.says = [ticket(), said("Drafted.")]
    call.say("OpenMeet, file a ticket for that too.")
    assert call.play(1) == "Drafted." and len(actions(call)) == 1

    # An agent that went quiet would leave the request unanswered.
    call.client.put(f"/transport/agents/{agent_id}", headers=OPERATOR, json={
        "name": "OpenDual", "risk": "sensitive_write", "visibility": "call_shareable"})
    remote = call.client.app.state.gateway.live.agents[agent_id]
    assert remote.takes_tasks
    remote.seen_at -= 120
    assert not remote.takes_tasks


def test_outside_agents_draft_too_and_are_always_held(call, world):
    _, trusted = call.add("OpenDual", "sensitive_write")
    _, other = call.add("Scout", "draft_write")
    _, reader = call.add("Notes", "read_only")
    join(call)
    for token in (trusted, other, reader):
        call.tool(token, "join_meeting", meeting_url=LINK)
    drafted = call.tool(trusted, "create_issue", title="Fix login")
    assert drafted["status"] == "awaiting_approval" and world.ran == []
    assert "may listen" in call.tool(reader, "create_issue", title="Fix login")
    assert "Choose one of" in call.tool(other, "create_issue", title="Fix login", app="github")
    assert "Check the title" in call.tool(other, "create_issue", title=" ")
    assert call.tool(other, "get_meeting_context")["your_drafts"] == []
    assert approve(call, actions(call)[0]).json()["status"] == "done"
    assert call.tool(trusted, "get_meeting_context")["your_drafts"][0]["result"] == "ENG-42"
    for index in range(20):
        call.tool(other, "send_message", text=f"Message {index}")
    assert "Too many" in call.tool(other, "send_message", text="One more")


def test_requests_match_what_each_app_expects(tmp_path):
    connectors = {}
    world = World()

    def do(operation):
        async def attempt(client):
            return await operation(Connectors(client, keys))
        return run(world, attempt)

    keys = store(tmp_path, **READY, github_repo="acme/web", jira_project="ENG")
    issue = {"title": "T", "description": "D", "assignee": "a@acme.example", "type": "Bug"}
    world.reply = lambda tool: httpx.Response(200, json={"result_type": "completed", "data": {
        "key": "ENG-7", "self": "https://api.example", "number": 12, "url": "https://api.github.com/x",
        "html_url": "https://github.com/acme/web/issues/12", "channel": {"id": "D777"}}})
    assert do(lambda c: create_issue(c, "jira", place="ENG", **issue)).result == "ENG-7"
    assert do(lambda c: create_issue(c, "github", place="acme/web", **issue)) == Done(
        "#12", "https://github.com/acme/web/issues/12")
    do(lambda c: send_message(c, to="#general", text="Hi"))
    do(lambda c: send_message(c, to="U0123456", text="Hi"))
    assert world.ran == [
        ("JIRA_CREATE_ISSUE", {"project_key": "ENG", "summary": "T", "issue_type": "Bug", "description": "D",
                               "assignee_name": "a@acme.example"}),
        ("GITHUB_CREATE_AN_ISSUE", {"owner": "acme", "repo": "web", "title": "T", "body": "D",
                                    "assignees": ["a@acme.example"]}),
        ("SLACK_SEND_MESSAGE", {"channel": "general", "markdown_text": "Hi"}),
        ("SLACK_OPEN_DM", {"users": "U0123456"}),
        ("SLACK_SEND_MESSAGE", {"channel": "D777", "markdown_text": "Hi"}),
    ]
    # Composio itself refuses anything outside this list, and the lookup session stays read-only.
    assert world.sessions[0]["tools"] == {"jira": {"enable": TOOLS["jira"]}}
    assert world.sessions[0]["toolkits"] == {"enable": ["jira"]}

    for status, reply, expected in (
        (403, {}, Failed), (502, {}, Unconfirmed), (200, {"result_type": "input_required"}, Failed),
        (200, {"result_type": "blocked", "message": "Held", "log_id": "l"}, Unconfirmed),
    ):
        world.reply = lambda tool: httpx.Response(status, json=reply)
        with pytest.raises(expected):
            do(lambda c: create_issue(c, "jira", place="ENG", **issue))
    with pytest.raises(Failed, match="no team"):
        do(lambda c: create_issue(c, "linear", place="Sales", **issue))
    with pytest.raises(Failed, match="owner/name"):
        do(lambda c: create_issue(c, "github", place="web", **issue))


@pytest.fixture
def tools_server():
    """A real MCP server on this machine."""
    server, calls = MCPServer("Shop", log_level=None), []

    def stock(item: str) -> str:
        """How many are left."""
        calls.append(("stock", item))
        return f"12 of {item}"

    def order(item: str) -> str:
        """Order more."""
        calls.append(("order", item))
        return "Order 9"

    server.add_tool(stock, annotations=ToolAnnotations(read_only_hint=True))
    server.add_tool(order)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    app = server.streamable_http_app(stateless_http=True, json_response=True)
    running = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    thread = threading.Thread(target=running.run)
    thread.start()
    while not running.started:
        time.sleep(0.01)
    yield SimpleNamespace(url=f"http://127.0.0.1:{port}/mcp?key=hidden", server=server, calls=calls)
    running.should_exit = True
    thread.join(5)


def test_own_tool_servers_do_only_what_the_operator_allowed(call, world, tools_server, monkeypatch):
    def send(method, path="", **options):
        return call.client.request(method, f"/transport/tool-servers{path}", headers=OPERATOR, **options)

    monkeypatch.delenv("OPENMEET_TOOL_HOSTS", raising=False)
    body = {"name": "Shop", "url": tools_server.url, "token": "t0ken"}
    assert "https" in send("POST", json=body).json()["detail"]
    refused = send("POST", json=body | {"url": "https://localhost/mcp"})
    assert refused.status_code == 409 and "private network" in refused.json()["detail"]
    monkeypatch.setenv("OPENMEET_TOOL_HOSTS", "127.0.0.1")
    added = send("POST", json=body)
    assert added.status_code == 201, added.text
    assert "hidden" not in added.text and "t0ken" not in send("GET").text
    server = added.json()
    assert [(tool["name"], tool["effect"], tool["says_read_only"]) for tool in server["tools"]] == [
        ("stock", "off", True), ("order", "off", False)]

    def ask(*replies):
        world.says, world.asked = [*replies], []
        return call.client.post("/transport/connectors/ask", headers=OPERATOR, json={"question": "Stock?"})

    def offered():
        return [item["function"]["name"] for item in world.asked[0]["tools"]]

    ask(said("I cannot."))
    assert not any("Shop" in name for name in offered())

    def rate(tool, effect, visibility="private_only"):
        return send("PUT", f"/{server['id']}/tools", json={"tool": tool, "effect": effect, "visibility": visibility})

    assert rate("nope", "read_only").status_code == 404
    rate("stock", "read_only")
    rate("order", "sensitive_write")
    ask(said("Which item?"))
    stock, order = (name for name in offered() if "Shop" in name)
    answer = ask(tool_call(stock, arguments_json='{"item": "pens"}'), said("12 pens."))
    assert answer.json() == {"answer": "12 pens.", "used": ["Shop"]} and tools_server.calls == [("stock", "pens")]
    assert "12 of pens" in world.asked[1]["messages"][-1]["content"]

    # In a call, a result only the operator may see is held back.
    join(call)
    world.says = [tool_call(stock, arguments_json='{"item": "ink"}'), said("12 of ink.")]
    call.say("OpenMeet, how much ink is left?")
    assert "approval" in call.play(1) and call.turn()["status"] == "awaiting_approval"

    ask(tool_call(order, arguments_json='{"item": "pens"}'), said("Drafted."))
    action, = actions(call)
    assert action["app"] == "Shop" and ("order", "pens") not in tools_server.calls
    ended = approve(call, action, arguments='{"item": "gold"}').json()  # Only the shown arguments can run.
    assert (ended["status"], tools_server.calls[-1]) == ("done", ("order", "pens")) and "Order 9" in ended["result"]

    # Turning a tool off also stops drafts that are already waiting.
    ask(tool_call(order, arguments_json='{"item": "ink"}'), said("Drafted."))
    rate("order", "off")
    assert approve(call, actions(call)[0]).json()["status"] == "failed" and len(tools_server.calls) == 3

    keys = call.client.app.state.credentials
    keys.cipher, right = type(keys.cipher)(type(keys.cipher).generate_key()), keys.cipher
    assert "another encryption key" in send("POST", f"/{server['id']}/refresh").json()["detail"]
    keys.cipher = right

    # A tool that changed since it was rated needs a new rating.
    tools_server.server.remove_tool("stock")

    def stock(item: str, everything: bool = False) -> str:
        """Now does something else."""
        return "?"

    tools_server.server.add_tool(stock)
    again = {tool["name"]: tool["effect"] for tool in send("POST", f"/{server['id']}/refresh").json()["tools"]}
    assert again == {"stock": "off", "order": "off"}
    assert send("DELETE", f"/{server['id']}").json() == {"deleted": True}


@pytest.mark.parametrize(("address", "public"), [
    ("8.8.8.8", True), ("2606:4700::1111", True), ("64:ff9b::808:808", True), ("10.0.0.1", False),
    ("127.0.0.1", False), ("169.254.169.254", False), ("100.64.0.1", False), ("::1", False), ("fd00::1", False),
    ("fe80::1%en0", False), ("::ffff:10.0.0.1", False), ("64:ff9b::a00:1", False), ("224.0.0.1", False),
])
def test_private_addresses(address, public):
    assert net.is_public(address) is public


def test_the_address_checked_is_the_address_used(monkeypatch):
    """A name that turns private after it was saved must not get through."""
    answers = iter([["93.184.216.34"], ["93.184.216.34", "127.0.0.1"]])
    connected = []

    class Backend:
        async def connect_tcp(self, host, *_):
            connected.append(host)

    async def main():
        async def resolve(host, port, **_):
            return [(0, 0, 0, "", (address, port)) for address in next(answers)]

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve, raising=False)
        guard = net.PublicOnly(Backend())
        await guard.connect_tcp("tools.example", 443)
        with pytest.raises(net.AddressError, match="private network"):
            await guard.connect_tcp("tools.example", 443)

    asyncio.run(main())
    assert connected == ["93.184.216.34"]


@pytest.mark.parametrize("url", ["http://example.com", "ftp://example.com", "https://a:b@example.com", "example.com",
                                 "https://", "https://example.com:x/"])
def test_unusable_addresses(url):
    with pytest.raises(net.AddressError):
        net.check_url(url)
