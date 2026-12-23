"""Outside agents sharing one bot: who may do what, whose turn it is, and what each can see."""

import asyncio
import json
import threading
import time
from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from openmeet_api.features.agent.speech import to_wav
from openmeet_api.features.meetings import floor
from openmeet_api.gateway import events
from openmeet_api.gateway.policy import allows, first_status
from openmeet_api.harness import EventBus, Reply, plain
from openmeet_api.main import create_app
from test_transport import OPERATOR, SETTINGS, FakeTransport, lifecycle, send_event, transcript


LINK = "https://zoom.us/j/12345678901"
SAME_MEETING = "https://us05web.zoom.us/j/12345678901?pwd=abc"


class Assistant:
    id, name, owner = "openmeet", "OpenMeet", ""

    def __init__(self, reply=Reply("I am the assistant.")):
        self.reply = reply

    def available(self):
        return True

    async def answer(self, question):
        return self.reply


class Call:
    """A running app with a fake meeting provider, seen from every side."""

    def __init__(self, client, provider, spoken):
        self.client, self.provider, self.spoken, self.said = client, provider, spoken, 0

    def add(self, name, risk, visibility="call_shareable", owner=""):
        added = self.client.post("/transport/agents", headers=OPERATOR, json={
            "name": name, "owner": owner, "risk": risk, "visibility": visibility})
        assert added.status_code == 201, added.text
        return added.json()["agent"]["id"], added.json()["token"]

    def tool(self, token, name, **arguments):
        result = self.client.post("/mcp", json={
            "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments},
        }, headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"})
        if result.status_code != 200:
            return result.status_code
        body = result.json()["result"]
        return body["content"][0]["text"] if body.get("isError") else body["structuredContent"]

    @property
    def session_id(self):
        return self.provider.joins[0].session_id

    def listen(self):
        send_event(self.client, "lifecycle", "on", lifecycle("in_call_recording", self.session_id, self.provider.id, 1))

    def say(self, text, speaker="Sam"):
        self.said += 1
        event = transcript(self.session_id, self.provider.id, speaker, text, self.said * 40)
        assert send_event(self.client, "transcript", f"c{self.said}", event).status_code == 204

    def state(self):
        return self.client.get(f"/transport/sessions/{self.session_id}", headers=OPERATOR).json()

    def turn(self, index=-1):
        return self.state()["turns"][index]

    def play(self, wanted):
        """Act as the bot's page until it has played `wanted` clips."""
        page = {"Authorization": f"Bearer {self.provider.joins[0].agent_url.split('#')[1]}"}
        deadline = time.monotonic() + 3
        while wanted and time.monotonic() < deadline:
            clip = self.client.get(f"/transport/agent/{self.session_id}/audio", headers=page)
            if clip.status_code == 200:
                path = f"/transport/agent/{self.session_id}/audio/{clip.headers['OpenMeet-Clip-Id']}"
                self.client.post(path, headers=page, json={"played": True})
                wanted -= 1
            time.sleep(0.005)
        return self.spoken[-1] if self.spoken and not wanted else None

    def decide(self, choice, turn):
        return self.client.post(
            f"/transport/sessions/{self.session_id}/turns/{turn['id']}/{choice}", headers=OPERATOR)


def start(monkeypatch, database=None, assistant=None):
    monkeypatch.setattr(floor, "GREETING_PAUSE", floor.timedelta(0))
    monkeypatch.setattr(floor, "TURN_PAUSE", 0)
    provider, spoken = FakeTransport(), []

    async def speak(text):
        spoken.append(text)
        return to_wav(b"\0\0" * 8)

    app = create_app(replace(SETTINGS, ai_keys={"openai": "k"}), provider, agent=assistant or Assistant(), speak=speak,
                     database=database)
    return TestClient(app), provider, spoken


@pytest.fixture
def call(db, monkeypatch):
    client, provider, spoken = start(monkeypatch, db)
    with client:
        yield Call(client, provider, spoken)


@pytest.mark.parametrize(("risk", "visibility", "action", "allowed"), [
    ("read_only", "call_shareable", "read", True), ("read_only", "call_shareable", "request_to_speak", False),
    ("draft_write", "call_shareable", "request_to_speak", True), ("draft_write", "call_shareable", "speak", False),
    ("sensitive_write", "call_shareable", "speak", True), ("sensitive_write", "private_only", "speak", False),
    ("sensitive_write", "private_only", "send_bot", False), ("draft_write", "private_only", "request_to_speak", True),
])
def test_policy(risk, visibility, action, allowed):
    assert allows(risk, visibility, action) is allowed


def test_only_a_trusted_shareable_agent_skips_approval():
    assert [first_status(risk, visibility) for risk in ("draft_write", "sensitive_write")
            for visibility in ("private_only", "call_shareable")] == [
        "private", "awaiting_approval", "private", "queued"]


def test_markdown_is_not_read_out():
    assert plain("## Status\n- **Ready** to `ship`, see [the board](https://x.test/1) [S1]\n* _Friday_ at 5") == (
        "Status\nReady to ship, see the board [S1]\nFriday at 5")
    assert plain("2 * 3 * 4 is a snake_case_name, not -5") == "2 * 3 * 4 is a snake_case_name, not -5"


def test_two_agents_share_one_bot_and_take_turns(call):
    _, dual = call.add("OpenDual", "sensitive_write", owner="Chirag")
    _, claude = call.add("Claude Code", "draft_write")
    _, reader = call.add("Notes", "read_only")

    assert "not send the bot" in call.tool(claude, "join_meeting", meeting_url=LINK)
    assert "not in a meeting" in call.tool(dual, "get_meeting_context")
    assert call.tool(dual, "join_meeting", meeting_url=LINK)["status"] == "joining"
    assert "Notes" not in str(call.tool(claude, "join_meeting", meeting_url=SAME_MEETING)["other_agents"])
    assert call.tool(reader, "join_meeting", meeting_url=LINK)["other_agents"] == ["OpenDual", "Claude Code"]
    assert "another meeting" in call.tool(claude, "join_meeting", meeting_url="https://zoom.us/j/99999999999")
    assert len(call.provider.joins) == 1
    call.listen()

    # A question by name goes to that agent only, and the answer says whose it is.
    call.say("Open dual, how is the release going?")
    asked = call.tool(dual, "wait_for_question", seconds=2)
    assert asked["question"] == "how is the release going?"
    assert (asked["in_meeting"], asked["meeting_id"]) == (True, str(call.session_id))
    assert call.tool(claude, "wait_for_question", seconds=0)["question"] is None
    assert "Nobody is waiting" in call.tool(claude, "request_to_speak", text="Mine!", question_id=asked["question_id"])
    call.tool(dual, "request_to_speak", text="On track. [S1] [S7]", sources=["Release board"],
              question_id=asked["question_id"])
    assert call.play(1) == "OpenDual, for Chirag. On track."
    state = call.state()
    assert (state["answer"], state["answer_by"]) == ("On track. [S1]", "OpenDual, for Chirag")
    assert state["turns"][-1]["status"] == "spoken"

    # What it says is private goes to the operator first, although it may speak on its own.
    assert call.tool(dual, "request_to_speak", text="From her mail.", private=True)["status"] == "awaiting_approval"
    assert call.decide("reject", call.turn()).status_code == 200
    began = time.monotonic()
    assert "between 1 and" in call.tool(dual, "request_to_speak", text="*a " * 30_000)
    assert time.monotonic() - began < 2

    # The other one needs approval, and a retry does not ask twice.
    held = call.tool(claude, "request_to_speak", text="Tests pass.", request_id="r1")
    assert held["status"] == "awaiting_approval"
    assert call.tool(claude, "request_to_speak", text="Tests pass.", request_id="r1") == held
    assert "already used" in call.tool(claude, "request_to_speak", text="Something else", request_id="r1")
    assert "need approval" in call.tool(claude, "speak", text="Now!")
    assert "may listen" in call.tool(reader, "request_to_speak", text="Hello")
    assert len(call.state()["turns"]) == 3 and len(call.spoken) == 1
    assert call.tool(dual, "get_meeting_context")["your_requests"][-1]["text"] != "Tests pass."
    assert call.decide("approve", call.turn()).json()["turns"][-1]["status"] in ("queued", "speaking")
    assert call.play(1) == "Claude Code. Tests pass."
    assert call.decide("approve", call.turn()).status_code == 409

    # The bot stays until the last agent leaves.
    assert call.tool(dual, "leave_meeting") == {"left": True, "bot_left": False}
    assert "not in a meeting" in call.tool(dual, "get_transcript")
    call.tool(reader, "leave_meeting")
    assert call.provider.leaves == []
    assert call.tool(claude, "leave_meeting") == {"left": True, "bot_left": True}
    assert call.provider.leaves == [call.provider.id]
    assert "just leaving" in call.tool(claude, "join_meeting", meeting_url=LINK)


def test_speak_waits_until_it_was_heard(call):
    _, token = call.add("OpenDual", "sensitive_write")
    call.tool(token, "join_meeting", meeting_url=LINK, bot_name="OpenDual")
    call.listen()
    results = []
    threads = [threading.Thread(target=lambda text=text: results.append(call.tool(token, "speak", text=text)))
               for text in ("First.", "Second.")]
    for thread in threads:
        thread.start()
    # The bot already carries the agent's name, so it does not introduce itself.
    assert call.play(2) in ("First.", "Second.")
    for thread in threads:
        thread.join(5)
    assert sorted(call.spoken) == ["First.", "Second."]
    assert [result["status"] for result in results] == ["spoken", "spoken"]


def test_waiting_for_a_question_ends_with_the_call(call):
    _, token = call.add("OpenDual", "sensitive_write")
    call.tool(token, "join_meeting", meeting_url=LINK)
    call.listen()
    waited = {}

    def wait():
        began = time.monotonic()
        waited.update(call.tool(token, "wait_for_question", seconds=20), took=time.monotonic() - began)

    waiting = threading.Thread(target=wait)
    waiting.start()
    time.sleep(0.5)
    send_event(call.client, "lifecycle", "end", lifecycle("call_ended", call.session_id, call.provider.id, 2))
    waiting.join(25)
    assert waited == {"question": None, "in_meeting": False, "took": waited["took"]} and waited["took"] < 5


def test_private_agents_and_revoked_tokens(call):
    agent_id, token = call.add("Scout", "sensitive_write", "private_only", owner="Chirag")
    assert "not send the bot" in call.tool(token, "join_meeting", meeting_url=LINK)
    session_id = uuid4()
    call.client.put(f"/transport/sessions/{session_id}", json={"meeting_url": LINK}, headers=OPERATOR)
    assert call.client.put(f"/transport/sessions/{session_id}/agents/{agent_id}", headers=OPERATOR).status_code == 200
    call.listen()

    call.say("Scout, what is in the mail?")
    asked = call.tool(token, "wait_for_question", seconds=2)
    note = call.tool(token, "request_to_speak", text="A secret.", question_id=asked["question_id"])
    assert note["status"] == "private"
    assert call.play(1) == floor.HELD["private"]
    assert call.decide("approve", call.turn()).status_code == 409
    assert "secret" not in json.dumps([call.spoken, call.state()["answer"]])

    assert call.client.get("/transport/sessions", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    replaced = call.client.post(f"/transport/agents/{agent_id}/token", headers=OPERATOR).json()["token"]
    assert call.tool(token, "get_transcript") == 401
    assert call.tool(replaced, "get_transcript")["captions"][0]["text"] == "Scout, what is in the mail?"
    call.client.delete(f"/transport/agents/{agent_id}", headers=OPERATOR)
    assert call.tool(replaced, "get_transcript") == 401
    assert call.state()["agents"] == [] and call.provider.leaves == []  # The operator sent this bot, so it stays.


def test_turns_survive_a_restart(call, db, monkeypatch):
    _, token = call.add("OpenDual", "draft_write")
    session_id = uuid4()
    call.client.put(f"/transport/sessions/{session_id}", json={"meeting_url": LINK}, headers=OPERATOR)
    call.tool(token, "join_meeting", meeting_url=LINK)
    call.listen()
    call.tool(token, "request_to_speak", text="Hello.", request_id="r1")
    client, _, _ = start(monkeypatch, db)
    with client:
        again = Call(client, call.provider, [])
        assert again.tool(token, "get_meeting_context")["your_requests"][0]["status"] == "expired"
        assert again.tool(token, "request_to_speak", text="Hello.", request_id="r1")["status"] == "expired"


def test_private_answers_wait_for_the_operator_and_stop_clears_the_queue(monkeypatch):
    client, provider, spoken = start(
        monkeypatch, assistant=Assistant(Reply("The contract is worth ten million.", private=True)))
    with client:
        call = Call(client, provider, spoken)
        client.put(f"/transport/sessions/{uuid4()}", json={"meeting_url": LINK}, headers=OPERATOR)
        call.listen()
        call.say("OpenMeet, any mail about the contract?")
        assert call.play(1) == floor.HELD["awaiting_approval"]
        assert "million" not in str(call.state()["answer"])
        turn = call.turn()
        assert (turn["status"], turn["question"]) == ("awaiting_approval", "any mail about the contract?")
        call.decide("approve", turn)
        assert call.play(1) == "The contract is worth ten million."

        call.say("OpenMeet, and the other contract?")
        call.play(1)
        call.decide("reject", call.turn())
        assert call.turn()["status"] == "rejected"

        monkeypatch.setattr(floor, "TURN_PAUSE", 60)
        call.say("OpenMeet, once more?")
        call.play(1)
        call.decide("approve", call.turn())
        assert call.turn()["status"] == "queued"
        call.say("OpenMeet, stop")
        assert call.turn()["status"] == "cancelled" and len(spoken) == 4


def test_event_stream_replays_what_was_missed(monkeypatch):
    monkeypatch.setattr(events, "PING_SECONDS", 0.01)
    meeting, hidden = uuid4(), uuid4()

    async def read(bus, last_id, during=lambda: None):
        async def allowed():
            return False

        lines = []
        async for chunk in events.stream(bus, last_id, lambda event: event.meeting_id == meeting, allowed):
            if not lines:
                during()
            lines.append(chunk)
        return [json.loads(line.split("data: ")[1])["type"] for line in lines if "data: " in line]

    async def main():
        bus = EventBus()
        bus.publish("meeting.lifecycle", meeting, status="joining")
        seen = bus.since(0)[1][0].id
        bus.publish("stage.updated", meeting, sharing=True)
        bus.publish("stage.updated", hidden, sharing=True)
        assert await read(bus, seen) == ["stage.updated"]
        assert await read(bus, None, lambda: bus.publish("agent.attached", meeting, agent="a")) == ["agent.attached"]
        assert await read(bus, seen - 5) == ["stream.reset", "meeting.lifecycle", "stage.updated", "agent.attached"]

    asyncio.run(main())
