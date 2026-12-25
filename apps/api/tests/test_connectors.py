import asyncio
import json

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from openmeet_api.core.ai import Endpoint
from openmeet_api.core.config import TransportSettings
from openmeet_api.core.credentials import CredentialStore, ProviderKeys
from openmeet_api.features.agent.answer import write_answer
from openmeet_api.features.connectors.tools import Connectors, Toolbox
from openmeet_api.main import create_app


SETTINGS = TransportSettings(
    public_url="https://openmeet.example", region="us-west-2", admin_token="op",
    encryption_key=Fernet.generate_key().decode())
CHAT = Endpoint("gemini", "m", "k", "https://ai.example")
ASK = {"question": "Any mail about the launch?", "transcript": [], "previous_answer": None}


def store(tmp_path, **values):
    keys = CredentialStore(SETTINGS, tmp_path / "keys")
    keys.save(ProviderKeys(**values))
    return keys


def call(name, /, **arguments):
    return {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [{
        "id": name, "type": "function", "extra_content": {"signature": "keep-me"},
        "function": {"name": name, "arguments": json.dumps(arguments)}}]}}]}


def run(handler, operation):
    async def main():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await operation(client)
    return asyncio.run(main())


def test_tools_stay_out_of_meetings_until_allowed(tmp_path):
    keys = store(tmp_path, treg_key="t", composio_key="c", composio_apps="gmail,unknown")

    def names(in_meeting):
        return [item["function"]["name"] for item in Toolbox(Connectors(None, keys), in_meeting=in_meeting).definitions]

    assert names(False) == ["web_search", "find_app_tools", "use_app_tool"]
    assert names(True) == []
    keys.save(ProviderKeys(treg_in_meetings=True))
    assert names(True) == ["web_search"]
    keys.save(ProviderKeys(treg_in_meetings=False))
    assert names(True) == [] and keys.saved.composio_key == "c"


def test_answer_from_a_connected_app_is_read_only(tmp_path):
    keys = store(tmp_path, composio_key="c", composio_apps="gmail")
    replies = iter([
        call("find_app_tools", task="find launch emails"),
        call("use_app_tool", name="GMAIL_FETCH_EMAILS", arguments_json='{"query": "launch"}'),
        {"choices": [{"message": {"content": "Yes, one from Dana this morning."}}]},
    ])
    chats, executed = [], []

    def respond(request):
        body = json.loads(request.content) if request.content else {}
        if request.url.host == "ai.example":
            chats.append(body)
            return httpx.Response(200, json=next(replies))
        assert request.headers["x-api-key"] == "c"
        if request.url.path.endswith("/session"):
            assert body["tags"]["enable"] == ["readOnlyHint"] and "destructiveHint" in body["tags"]["disable"]
            assert body["workbench"] == body["proxy_execute"] == {"enable": False}
            return httpx.Response(201, json={"session_id": "s1"})
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json={
                "results": [{"primary_tool_slugs": ["GMAIL_FETCH_EMAILS"]}],
                "toolkit_connection_statuses": [{"toolkit": "gmail", "has_active_connection": True}],
                "tool_schemas": {"GMAIL_FETCH_EMAILS": {"toolkit": "gmail", "hasFullSchema": True,
                                                        "input_schema": {"type": "object"}}}})
        executed.append(body)
        return httpx.Response(200, json={"result_type": "completed", "data": {"messages": ["Launch on Friday"]}})

    async def ask(client):
        toolbox = Toolbox(Connectors(client, keys), in_meeting=False)
        return await write_answer(client, CHAT, ASK, toolbox), toolbox.used

    assert run(respond, ask) == ("Yes, one from Dana this morning.", ["Gmail"])
    assert executed == [{"tool_slug": "GMAIL_FETCH_EMAILS", "arguments": {"query": "launch"}}]
    assert chats[1]["messages"][2]["tool_calls"][0]["extra_content"] == {"signature": "keep-me"}
    assert "Launch on Friday" in chats[2]["messages"][-1]["content"]


def test_app_results_are_private_in_a_meeting_unless_everyone_may_ask(tmp_path):
    def private(in_meeting, before=False):
        async def attempt(client):
            toolbox = Toolbox(Connectors(client, keys), in_meeting=in_meeting)
            toolbox.private = before
            toolbox.found["GMAIL_FETCH_EMAILS"] = "gmail"
            await toolbox.run("use_app_tool", '{"name": "GMAIL_FETCH_EMAILS", "arguments_json": "{}"}')
            return toolbox.private
        return run(lambda request: httpx.Response(500), attempt)  # Even a failure counts.

    keys = store(tmp_path, composio_key="c", composio_apps="gmail", composio_in_meetings=True)
    assert private(True) and not private(False)
    keys.save(ProviderKeys(composio_everyone=True))
    assert not private(True)
    assert private(True, before=True)  # What another tool found stays private.


def test_a_tool_that_was_not_looked_up_is_refused(tmp_path):
    keys = store(tmp_path, composio_key="c", composio_apps="gmail")

    async def attempt(client):
        toolbox = Toolbox(Connectors(client, keys), in_meeting=False)
        return [json.loads(await toolbox.run(name, arguments)) for name, arguments in (
            ("use_app_tool", '{"name": "GMAIL_SEND_EMAIL", "arguments_json": "{}"}'),
            ("web_search", '{"query": "x"}'), ("use_app_tool", "not json"), ("find_app_tools", '{"wrong": 1}'))]

    results = run(lambda request: httpx.Response(500), attempt)
    assert all("error" in result for result in results)


def test_the_model_cannot_loop_on_tools_forever(tmp_path):
    keys = store(tmp_path, treg_key="t")
    chats = []

    def respond(request):
        if request.url.host == "treg.to":
            assert request.headers["X-Treg-Route-Max-Cost"] == "0.01"
            return httpx.Response(200, json={"output": {"results": [{"title": "News"}]}})
        chats.append(json.loads(request.content))
        return httpx.Response(200, json=call("web_search", query="again") if "tools" in chats[-1]
                              else {"choices": [{"message": {"content": "Here is what I found."}}]})

    async def ask(client):
        return await write_answer(client, CHAT, ASK, Toolbox(Connectors(client, keys), in_meeting=False))

    assert run(respond, ask) == "Here is what I found."
    assert len(chats) == 5


def test_connector_routes_need_the_operator_and_hide_keys(tmp_path):
    with TestClient(create_app(SETTINGS, credential_path=tmp_path / "keys")) as client:
        assert client.get("/transport/connectors").status_code == 401
        auth = {"Authorization": "Bearer op"}
        client.put("/transport/settings", headers=auth, json={"treg_key": "treg-secret", "treg_in_meetings": True})
        shown = client.get("/transport/connectors", headers=auth)
        assert shown.json()["treg"] == {"configured": True, "in_meetings": True}
        assert "treg-secret" not in shown.text
        assert client.post("/transport/connectors/link/gmail", headers=auth,
                           json={"callback_url": "http://localhost:3000/console"}).status_code == 409
