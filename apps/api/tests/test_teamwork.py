"""Speaking up unasked, standing in for someone, private messages, and showing finished work."""

import json
import time
from uuid import uuid4

import httpx
import pytest

from openmeet_api.core.credentials import ProviderKeys
from openmeet_api.features.agent.assistant import Assistant
from openmeet_api.features.meetings import floor
from openmeet_api.features.meetings.conversation import question_for, reply_to_offer
from openmeet_api.features.proactive import watcher
from openmeet_api.features.proactive.watcher import OFFER, _pause_after
from openmeet_api.transports.base import Utterance
from test_actions import said
from test_connectors import call as tool_call, store
from test_gateway import LINK, Call, start
from test_transport import OPERATOR, lifecycle, send_event


FOUND = "Dana wrote this morning that the launch moved to Friday."
SECRETS = ("Dana", "Friday", "Gmail")


class World:
    """The AI provider and a connected mailbox. `topic` is what people are talking about."""

    def __init__(self):
        self.topic, self.finds, self.looks_first = ("Launch date", "launch date email"), FOUND, True
        self.answer, self.topics, self.looked, self.asked, self.sessions = "Sure.", [], [], [], []

    def __call__(self, request):
        body = json.loads(request.content)
        path = request.url.path
        if path.endswith("/chat/completions"):
            system = body["messages"][0]["content"]
            if system == watcher.TOPIC_PROMPT:
                self.topics.append(json.loads(body["messages"][1]["content"]))
                return httpx.Response(200, json=said(json.dumps(dict(zip(("topic", "search"), self.topic)))))
            if system == watcher.LOOK_PROMPT:
                steps = sum(message["role"] == "tool" for message in body["messages"])
                if steps == 0:
                    self.looked.append(body)
                if self.looks_first and steps < 2:
                    return httpx.Response(200, json=[
                        tool_call("find_app_tools", task="find launch emails"),
                        tool_call("use_app_tool", name="GMAIL_FETCH_EMAILS", arguments_json="{}")][steps])
                return httpx.Response(200, json=said(self.finds))
            self.asked.append(body)
            return httpx.Response(200, json=said(self.answer))
        if path.endswith("/session"):
            self.sessions.append(body)
            return httpx.Response(201, json={"session_id": "s1"})
        if path.endswith("/search"):
            return httpx.Response(200, json={
                "results": [{"primary_tool_slugs": ["GMAIL_FETCH_EMAILS"]}],
                "toolkit_connection_statuses": [{"toolkit": "gmail", "has_active_connection": True}],
                "tool_schemas": {"GMAIL_FETCH_EMAILS": {"toolkit": "gmail", "hasFullSchema": True, "input_schema": {}}}})
        return httpx.Response(200, json={"result_type": "completed", "data": {"messages": ["Launch on Friday"]}})


@pytest.fixture
def world():
    return World()


@pytest.fixture
def call(db, monkeypatch, world, tmp_path):
    monkeypatch.setenv("OPENMEET_CREDENTIALS_FILE", str(tmp_path / "keys"))
    monkeypatch.setattr(watcher, "MIN_CAPTIONS", 1)
    monkeypatch.setattr(watcher, "MIN_SECONDS", 0)
    monkeypatch.setattr(floor, "OFFER_PAUSE", 0)
    client, provider, spoken = start(monkeypatch, db)
    with client:
        state = client.app.state
        state.credentials.cipher = store(tmp_path / "other").cipher
        # The web search costs money per search, so nothing may use it unasked.
        state.credentials.saved = ProviderKeys(
            gemini_key="k", chat_provider="gemini", composio_key="c", composio_apps="gmail,linear",
            linear_team="Engineering", treg_key="t")
        fake = httpx.AsyncClient(transport=httpx.MockTransport(world))
        state.http = state.connectors.client = fake
        state.floor.agent = Assistant(fake, state.credentials, state.connectors, None, state.actions)
        client.put(f"/transport/sessions/{uuid4()}", json={"meeting_url": LINK}, headers=OPERATOR)
        call = Call(client, provider, spoken)
        call.listen()
        yield call


def level(call, value):
    reply = call.client.put("/transport/proactive", json={"level": value}, headers=OPERATOR)
    assert reply.status_code == 200, reply.text
    return reply.json()


def settle(call):
    """Wait for a lookup in progress."""
    deadline = time.monotonic() + 3
    while call.client.app.state.watcher.tasks and time.monotonic() < deadline:
        time.sleep(0.01)
        call.state()
    assert not call.client.app.state.watcher.tasks


def kinds(call):
    return [(turn["kind"], turn["status"]) for turn in call.state()["turns"]]


def path(call, rest):
    return f"/transport/sessions/{call.session_id}/{rest}"


def test_notes_stay_private_until_the_operator_shares_them(call, world):
    call.say("When is the launch again?")
    settle(call)
    assert world.topics == [] and kinds(call) == []  # Off by default.

    assert level(call, "private")["level"] == "private"
    _, token = call.add("Scout", "sensitive_write")
    call.tool(token, "join_meeting", meeting_url=LINK)
    call.say("I think the launch date slipped.")
    settle(call)
    note = call.turn()
    assert (note["kind"], note["status"], note["title"], note["text"]) == ("note", "noted", "Launch date", FOUND)
    assert note["sources"][0]["filename"] == "Gmail"
    assert call.play(0) is None and call.spoken == []
    assert FOUND not in json.dumps(call.tool(token, "get_meeting_context"))
    # It looked with tools that can only read, and none that cost money or draft work.
    offered = {item["function"]["name"] for item in world.looked[0]["tools"]}
    assert offered == {"find_app_tools", "use_app_tool"}
    assert world.sessions[0]["tags"]["enable"] == ["readOnlyHint"]

    # The same topic is not looked up again, whatever the capitals.
    world.topic = ("launch DATE", "launch")
    call.say("So Friday, or not?")
    settle(call)
    assert world.topics[-1]["known_topics"] == ["Launch date"] and len(world.looked) == 1

    assert call.client.post(path(call, f"turns/{note['id']}/approve")).status_code == 401
    assert call.decide("approve", note).status_code == 200
    assert call.play(1) == FOUND and call.turn()["status"] == "spoken"
    status = call.client.get("/transport/proactive", headers=OPERATOR).json()
    assert (status["notes"], status["shared"], status["dismissed"], status["offers"]) == (1, 1, 0, 0)


def test_only_something_with_a_source_becomes_a_note(call, world):
    level(call, "private")
    for topic, finds, looks in (("One", "NOTHING.", True), ("Two", "I believe it is Friday.", False), ("", FOUND, True)):
        world.topic, world.finds, world.looks_first = (topic, "search"), finds, looks
        call.say("Hm.")
        settle(call)
    assert kinds(call) == [] and len(world.looked) == 2


def test_an_offer_reveals_nothing_and_a_voice_cannot_accept_it(call, world):
    level(call, "ask")
    call.say("I think the launch date slipped.")
    settle(call)
    assert [kind for kind, _ in kinds(call)] == ["note", "offer"]
    assert call.play(1) == OFFER and not any(word in OFFER for word in SECRETS)

    level(call, "private")
    call.say("OpenMeet, yes please, go ahead.", speaker="Chirag")
    assert call.play(1) == "That needs approval in the console first."
    assert kinds(call)[0] == ("note", "noted") and call.state()["latest_question"] is None

    call.say("OpenMeet, not now thanks.")
    assert world.asked == [] and call.state()["latest_question"] is None
    note = call.state()["turns"][0]
    assert call.decide("reject", note).json()["turns"][0]["status"] == "rejected"
    assert call.decide("approve", note).status_code == 409
    assert FOUND not in call.spoken


def test_offers_wait_behind_everything_else(call, world, monkeypatch):
    monkeypatch.setattr(floor, "TURN_PAUSE", 60)
    level(call, "ask")
    call.say("I think the launch date slipped.")
    settle(call)
    _, token = call.add("Scout", "sensitive_write")
    call.tool(token, "join_meeting", meeting_url=LINK)
    call.tool(token, "request_to_speak", text="Tests pass.")
    monkeypatch.setattr(floor, "TURN_PAUSE", 0)
    monkeypatch.setattr(floor, "OFFER_PAUSE", 60)
    assert call.play(1) == "Scout. Tests pass."
    assert kinds(call)[1] == ("offer", "queued")
    # A direct question comes first, and saying no drops the offer.
    call.say("OpenMeet, are you there?")
    assert call.play(1) == "Sure."
    assert kinds(call)[1] == ("offer", "queued")
    call.say("OpenMeet, not now.")
    assert kinds(call)[1] == ("offer", "cancelled") and len(call.spoken) == 2


def test_nobody_is_talked_over(call, monkeypatch):
    _, token = call.add("Scout", "sensitive_write")
    call.tool(token, "join_meeting", meeting_url=LINK)
    call.tool(token, "request_to_speak", text="Tests pass.")
    deadline = time.monotonic() + 3
    while call.state()["playback"] != "queued" and time.monotonic() < deadline:
        time.sleep(0.01)
    # The audio is ready, but someone started talking in the meantime.
    monkeypatch.setattr(floor, "TURN_PAUSE", 60)
    call.say("One more thing.")
    page = {"Authorization": f"Bearer {call.provider.joins[0].agent_url.split('#')[1]}"}
    assert call.client.get(f"/transport/agent/{call.session_id}/audio", headers=page).status_code == 204
    monkeypatch.setattr(floor, "TURN_PAUSE", 0)
    assert call.play(1) == "Scout. Tests pass."


def hand_over(call, **values):
    return call.client.put(path(call, "handover"), headers=OPERATOR, json={
        "agent_id": "openmeet", "person": "Chirag", "brief": "The release is on Tuesday.", "approve": False} | values)


def test_the_assistant_stands_in_within_its_brief(call, world):
    assert hand_over(call, person="<b>").status_code == 422
    assert hand_over(call, agent_id=str(uuid4())).status_code == 409
    assert hand_over(call).json()["handover"]["person"] == "Chirag"
    assert "Chirag has stepped out" in call.play(1)

    world.answer = "The release is on Tuesday."
    call.say("Chirag is out today, I think.")
    assert call.state()["latest_question"] is None
    call.say("Chirag, when is the release?")
    assert call.play(1) == "OpenMeet, for Chirag. The release is on Tuesday."
    sent = world.asked[-1]
    assert "tools" not in sent and "Never agree" in sent["messages"][0]["content"]
    assert json.loads(sent["messages"][1]["content"])["brief"] == "The release is on Tuesday."
    # Asked by its own name it is itself again, without the brief.
    call.say("OpenMeet, are you there?")
    assert call.play(1) == "The release is on Tuesday."
    assert "brief" not in json.loads(world.asked[-1]["messages"][1]["content"])

    assert hand_over(call, approve=True).status_code == 200
    call.play(1)
    call.say("Chirag, can you take the login bug?")
    assert call.play(1) == floor.HELD["awaiting_approval"]
    held = call.turn()
    assert (held["status"], held["owner"]) == ("awaiting_approval", "Chirag")
    call.decide("approve", held)
    assert call.play(1) == "OpenMeet, for Chirag. The release is on Tuesday."

    assert call.client.delete(path(call, "handover"), headers=OPERATOR).json()["handover"] is None
    assert call.play(1) == "I've stopped answering for Chirag."
    asked = len(world.asked)
    call.say("Chirag, when is the release?")
    assert len(world.asked) == asked


def test_an_agent_stands_in_until_it_leaves(call, db, monkeypatch):
    agent_id, token = call.add("OpenDual", "sensitive_write", owner="Sam")
    call.tool(token, "join_meeting", meeting_url=LINK)
    assert hand_over(call, agent_id=agent_id, approve=True).status_code == 200
    call.play(1)
    call.say("What do you think, Chirag?")
    asked = call.tool(token, "wait_for_question", seconds=3)
    assert asked["question"] == "What do you think?"
    assert asked["answering_for"] == {"person": "Chirag", "limits": "The release is on Tuesday."}
    # Trusted to speak freely for itself, but not for someone else.
    answer = call.tool(token, "request_to_speak", text="Tuesday.", question_id=asked["question_id"])
    assert answer["status"] == "awaiting_approval"
    call.play(1)
    call.decide("approve", call.turn())
    assert call.play(1) == "OpenDual, for Chirag. Tuesday."

    client, _, _ = start(monkeypatch, db)
    with client:
        assert Call(client, call.provider, []).state()["handover"]["agent_id"] == agent_id
    call.tool(token, "leave_meeting")
    assert call.state()["handover"] is None and call.play(1) == "I've stopped answering for Chirag."


def test_private_messages_reach_only_their_agent(call, world):
    dual_id, dual = call.add("OpenDual", "read_only", "private_only")
    _, other = call.add("Scout", "sensitive_write")
    for token in (dual, other):
        call.tool(token, "join_meeting", meeting_url=LINK)

    def write(text, agent_id="openmeet"):
        return call.client.post(path(call, "messages"), json={"agent_id": agent_id, "text": text}, headers=OPERATOR)

    assert write("Check the budget.", dual_id).status_code == 200
    assert "messages" not in call.tool(other, "wait_for_question", seconds=0)
    assert call.tool(dual, "wait_for_question", seconds=0)["messages"] == ["Check the budget."]
    assert "messages" not in call.tool(dual, "wait_for_question", seconds=0)
    assert call.tool(dual, "message_operator", text="It is over by ten percent.") == {"sent": True}
    assert "between 1 and 2000" in call.tool(dual, "message_operator", text=" ")
    assert [item["from"] for item in call.tool(dual, "get_meeting_context")["private_messages"]] == ["operator", "you"]
    assert call.tool(other, "get_meeting_context")["private_messages"] == []

    call.say("We picked blue.")
    world.answer = "They picked blue."
    replies = write("What did I miss?").json()
    assert [(item["agent"], item["text"]) for item in replies][-1] == ("OpenMeet", "They picked blue.")
    assert "We picked blue." in world.asked[-1]["messages"][1]["content"]
    assert write("Hello", str(uuid4())).status_code == 409
    assert call.client.get(path(call, "messages")).status_code == 401
    assert call.spoken == []


def test_finished_work_is_shown_after_approval(call):
    _, token = call.add("OpenDual", "sensitive_write", owner="Chirag")
    _, private = call.add("Notes", "sensitive_write", "private_only")
    for agent in (token, private):
        call.tool(agent, "join_meeting", meeting_url=LINK)
    assert "may not show" in call.tool(private, "show_work", title="Plan", text="1. Ship")
    assert "title of up to" in call.tool(token, "show_work", title="", text="1. Ship")
    asked = call.tool(token, "show_work", title="Plan", text="1. Ship <b>it</b>", request_id="w1")
    assert asked["status"] == "awaiting_approval" == call.tool(
        token, "show_work", title="Plan", text="1. Ship <b>it</b>", request_id="w1")["status"]
    screen = call.client.app.state.probe.sessions[call.session_id].screen
    assert screen()["work"] is None and getattr(call.provider, "shared", None) is None

    shown = call.decide("approve", call.turn()).json()
    assert shown["sharing"] and shown["turns"][-1]["status"] == "on_screen" and call.provider.shared
    assert screen()["work"] == {"title": "Plan", "text": "1. Ship <b>it</b>", "by": "OpenDual"}
    assert call.spoken == []

    # One at a time.
    call.tool(token, "show_work", title="Budget", text="Ten")
    call.decide("approve", call.turn())
    assert [turn["status"] for turn in call.state()["turns"]] == ["taken_down", "on_screen"]
    assert call.client.delete(path(call, "work"), headers=OPERATOR).json()["sharing"] is True
    assert screen()["work"] is None

    waiting = call.tool(token, "show_work", title="Late", text="Too late")
    send_event(call.client, "lifecycle", "off", lifecycle("done", call.session_id, call.provider.id, 9))
    assert next(turn for turn in call.state()["turns"] if turn["id"] == waiting["turn_id"])["status"] == "cancelled"


def test_replaying_a_past_meeting_saves_and_says_nothing(call, world):
    assert call.client.post(path(call, "proactive/replay"), headers=OPERATOR).status_code == 409
    call.say("I think the launch date slipped.")
    call.say("Anything else?")
    send_event(call.client, "lifecycle", "off", lifecycle("done", call.session_id, call.provider.id, 9))
    result = call.client.post(path(call, "proactive/replay"), headers=OPERATOR).json()
    note, = result["notes"]
    assert result["complete"] and (note["topic"], note["text"], note["at"]) == ("Launch date", FOUND, 40)
    assert note["said_at"] and not note["interrupts"]
    assert kinds(call) == [] and call.spoken == []


def spoken_at(*times):
    return [Utterance(1, "Sam", "Words", begin, end) for begin, end in times]


def test_replay_finds_the_pause_an_offer_would_have_used():
    assert _pause_after(spoken_at((0, 2), (3, 5), (30, 31)), 0) == (9, False)
    assert _pause_after(spoken_at((0, 2), (8, 9), (10, 11)), 0) == (6, True)  # Someone starts after two seconds of it.
    assert _pause_after(spoken_at(*((at, at + 1) for at in range(0, 200, 2))), 0) == (None, False)
    assert _pause_after(spoken_at((0, 2)), 0) == (6, False)


@pytest.mark.parametrize(("text", "question"), [
    ("Chirag, when is the release?", "when is the release?"),
    ("Hey Chirag, can you take this", "can you take this"),
    ("chirag when is the release?", "when is the release?"),
    ("What do you think, Chirag?", "What do you think?"),
    ("Chirag is out today", None), ("Chirag will do it", None), ("Chirag, thanks", None),
    ("What about Chirag?", None), ("Did Chirag send it?", None), ("Chiragh, when?", None),
])
def test_questions_for_someone_who_stepped_out(text, question):
    assert question_for(Utterance(1, "Sam", text, 0, 1), "Chirag", "OpenMeet") == question


def test_only_a_reply_by_name_answers_an_offer():
    def reply(text, speaker="Sam"):
        return reply_to_offer(Utterance(1, speaker, text, 0, 1), ["OpenMeet"])

    assert [reply("OpenMeet, not now"), reply("Open mate, no thanks."), reply("OpenMeet, yes, go ahead")] == [
        False, False, True]
    assert [reply("Not now"), reply("OpenMeet, yes or no?"), reply("OpenMeet, not now", "OpenMeet")] == [None] * 3
