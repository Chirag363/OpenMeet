"""Decisions and commitments: who said them, how they changed between meetings, and whether the work got done."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import httpx
import pytest

from openmeet_api.core.ai import Endpoint, complete
from openmeet_api.core.credentials import ProviderKeys
from openmeet_api.features.agent.assistant import Assistant
from openmeet_api.features.connectors.reads import Ticket, progress, ticket
from openmeet_api.features.connectors.tools import Connectors, Toolbox
from openmeet_api.features.connectors.writes import Failed
from openmeet_api.features.meetings import floor
from openmeet_api.features.outcomes.outcomes import PAST, _was_read
from openmeet_api.jobs import queue
from openmeet_api.jobs.queue import claim, enqueue
from openmeet_api.worker import process
from test_actions import said
from test_connectors import call as tool_call, run as with_client, store
from test_gateway import LINK, Call, start
from test_transport import OPERATOR


def item(kind, text, line=1, topic="Pricing", owner=None, due=None):
    return {"kind": kind, "text": text, "topic": topic, "line": line, "owner": owner, "due": due}


class World:
    """The AI provider, GitHub, and Composio, each with what it should say next."""

    def __init__(self):
        self.notes, self.pairs, self.main, self.found, self.asked = [], {}, [], [], []
        self.issue = {"state": "open", "pull_request": {"merged_at": None}}
        self.compared = None

    def __call__(self, request):
        if request.url.host == "api.github.com":
            return httpx.Response(200, json=self.issue)
        if not request.url.path.endswith("/chat/completions"):
            if request.url.path.endswith("/search"):
                return httpx.Response(200, json={
                    "results": [{"primary_tool_slugs": ["LINEAR_SEARCH"]}],
                    "tool_schemas": {"LINEAR_SEARCH": {"toolkit": "linear", "input_schema": {"type": "object"}}}})
            return httpx.Response(200, json={"session_id": "s1", "result_type": "completed", "data": self.found})
        body = json.loads(request.content)
        system = body["messages"][0]["content"]
        if system.startswith("Take notes"):
            reply = said(json.dumps({"overview": "They met.", "items": self.notes}))
        elif system.startswith("Connect the notes"):
            self.compared = json.loads(body["messages"][1]["content"])
            reply = said(json.dumps({"same": [], "finished": [], "work": []} | {
                name: [{"new": new, "other": other} for new, other in pairs] for name, pairs in self.pairs.items()}))
        else:
            self.asked.append(body)
            reply = self.main.pop(0)
        return httpx.Response(200, json=reply)


@pytest.fixture
def world():
    return World()


@pytest.fixture
def call(db, monkeypatch, world, tmp_path):
    monkeypatch.setenv("OPENMEET_CREDENTIALS_FILE", str(tmp_path / "keys"))
    monkeypatch.setenv("OPENMEET_ADMIN_TOKEN", "fixture-only-operator-token-123456789")
    monkeypatch.setenv("OPENMEET_PUBLIC_URL", "https://openmeet.example")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    client, provider, heard = start(monkeypatch, db)
    with client:
        state = client.app.state
        state.credentials.cipher = store(tmp_path / "other").cipher
        state.credentials.saved = ProviderKeys(
            gemini_key="k", chat_provider="gemini", composio_key="c", composio_apps="linear", linear_team="Engineering")
        fake = httpx.AsyncClient(transport=httpx.MockTransport(world))
        state.http = state.connectors.client = fake
        state.floor.agent = Assistant(
            fake, state.credentials, state.connectors, None, state.actions, state.tasks, state.outcomes)
        call = Call(client, provider, heard)
        call.db, call.world = db, world
        yield call


def meeting(call, notes, *captions, days_ago=1, agent=None, **pairs):
    """A meeting that has ended, with what the model makes of it."""
    meeting_id = uuid4()

    async def run():
        async with call.db.transaction() as conn:
            await conn.execute(
                """INSERT INTO meetings (id, platform, name, url_digest, agent_token_digest, status, created_at)
                   VALUES (%s, 'zoom', 'OpenMeet', '', '', 'ended', %s)""",
                (meeting_id, datetime.now(timezone.utc) - timedelta(days=days_ago)))
            if agent:
                await conn.execute("INSERT INTO meeting_agents VALUES (%s, %s)", (meeting_id, agent))
            for number, (speaker, text) in enumerate(captions):
                await conn.execute("INSERT INTO meeting_events VALUES (%s, %s)", (meeting_id, str(number)))
                await conn.execute("INSERT INTO utterances VALUES (%s, %s, 1, %s, %s, %s, NULL)",
                                   (meeting_id, str(number), speaker, text, number * 10.0))
        await summarize(call, meeting_id, notes, pairs)

    asyncio.run(run())
    return str(meeting_id)


async def summarize(call, meeting_id, notes, pairs):
    call.world.notes, call.world.pairs = notes, pairs
    async with call.db.transaction() as conn:
        await enqueue(conn, "summary", meeting_id)
    async with httpx.AsyncClient(transport=httpx.MockTransport(call.world)) as client:
        await process(call.db, client, await claim(call.db, "summary"))


def outcomes(call, **query):
    response = call.client.get("/transport/outcomes", params=query, headers=OPERATOR)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def post(call, outcome, path="", **body):
    return call.client.post(f"/transport/outcomes/{outcome['id']}{path}", headers=OPERATOR, json=body or None)


def test_who_said_it_comes_from_the_captions(call):
    first = meeting(call, [
        item("decision", "The price is 10 dollars.", 2), item("commitment", "Write the pricing page.", 3, owner="Priya", due="Friday"),
        item("question", "Is there a yearly plan?", 99), item("finished", "The logo is done.", 1), item("risk", " ", 1),
    ], ("Sam", "Hello."), ("Sam", "Ten dollars then."), ("Priya", "I'll write the page by Friday."))
    found = outcomes(call, meeting_id=first)
    # A line that does not exist names nobody, and an empty item or old news is not kept.
    assert [(row["kind"], row["said_by"], row["at_seconds"], row["quote"]) for row in found] == [
        ("decision", "Sam", 10.0, "Ten dollars then."), ("commitment", "Priya", 20.0, "I'll write the page by Friday."),
        ("question", "", None, "")]
    assert (found[1]["owner"], found[1]["due"], found[1]["status"]) == ("Priya", "Friday", "open")
    assert call.world.compared["earlier"] == []
    summary = call.client.get(f"/transport/sessions/{first}", headers=OPERATOR).json()["summary"]
    assert summary["decisions"] == ["The price is 10 dollars."]
    assert summary["action_items"] == [{"task": "Write the pricing page.", "owner": "Priya", "due": "Friday"}]
    assert [row["text"] for row in outcomes(call, q="priya PAGE")] == ["Write the pricing page."]
    assert outcomes(call, kind="risk") == [] and outcomes(call, q="100%") == []


def test_a_later_meeting_changes_and_finishes_what_came_before(call):
    first = meeting(call, [
        item("decision", "The price is 10 dollars."), item("commitment", "Write the pricing page.", owner="Priya"),
        item("question", "Is there a yearly plan?")], ("Sam", "Ten dollars."), days_ago=7)
    second = meeting(
        call, [item("decision", "The price is 12 dollars."), item("decision", "There is no yearly plan."),
               item("finished", "The pricing page is live.", 2)],
        ("Lee", "Make it twelve."), ("Priya", "The page is live."), days_ago=1,
        # Pairs that make no sense are ignored: unknown ids, and a decision that replaces a commitment.
        same=[("N1", "E1"), ("N2", "E3"), ("N9", "E1"), ("N1", "E2"), ("N2", "E2")], finished=[("N3", "E2"), ("N1", "E2")],
        work=[("N1", "W1")])
    assert {row["id"]: row["kind"] for row in call.world.compared["new"]} == {"N1": "decision", "N2": "decision", "N3": "finished"}
    latest = {row["text"]: row for row in outcomes(call)}
    assert set(latest) == {"The price is 12 dollars.", "There is no yearly plan.", "Write the pricing page."}
    before, = latest["The price is 12 dollars."]["earlier"]
    assert (before["text"], before["said_by"], before["meeting_id"]) == ("The price is 10 dollars.", "Sam", first)
    assert latest["There is no yearly plan."]["earlier"][0]["kind"] == "question"
    page = latest["Write the pricing page."]
    assert (page["status"], page["note"], page["closed_in"]) == ("done", "Priya said it is finished", second)
    old = outcomes(call, meeting_id=first)[0]
    assert old["later"]["text"] == "The price is 12 dollars."

    # The same summary again gives the same result, and leaves alone what the operator changed.
    twelve = latest["The price is 12 dollars."]
    assert post(call, twelve, status="done").json()["note"] == "You marked this"
    asyncio.run(summarize(call, UUID(second), call.world.notes, call.world.pairs))
    again = outcomes(call, meeting_id=second)
    assert sorted(row["text"] for row in again) == ["The price is 12 dollars.", "There is no yearly plan."]
    assert next(row for row in again if row["id"] == twelve["id"])["earlier"][0]["text"] == "The price is 10 dollars."

    # Deleting a meeting takes its words along, and what it had replaced stands again.
    assert call.client.delete(f"/transport/sessions/{second}", headers=OPERATOR).status_code == 200
    assert {row["text"] for row in outcomes(call)} == {
        "The price is 10 dollars.", "Is there a yearly plan?", "Write the pricing page."}


def test_corrections_and_removals_survive_another_summary(call):
    said_then = [item("decision", "The price is 10 dollars."), item("decision", "The trial is 30 days."),
                 item("commitment", "Write the pricing page.", 2, owner="Pria", due="Friday"), item("risk", "Lawyers.", None)]
    first = meeting(call, said_then, ("Sam", "Ten dollars, and a month of trial."), ("Priya", "I'll write the page."))
    price, trial, page, risk = outcomes(call, meeting_id=first)
    for wrong in ({}, {"text": " "}, {"text": "x" * 501}, {"said_by": "Lee"}):
        assert post(call, price, **wrong).status_code == 422
    fixed = post(call, price, text="The price is 12 dollars.").json()
    assert (fixed["text"], fixed["quote"], fixed["said_by"]) == ("The price is 12 dollars.", "Ten dollars, and a month of trial.", "Sam")
    fixed = post(call, page, owner="Priya", due="").json()
    assert (fixed["text"], fixed["owner"], fixed["due"]) == ("Write the pricing page.", "Priya", "")
    for wrong in (trial, risk):
        assert call.client.delete(f"/transport/outcomes/{wrong['id']}", headers=OPERATOR).status_code == 200

    # Worded differently, and in another order, but from the same captions. Only what is really new is added.
    again = [item("decision", "A trial takes 30 days."), said_then[0], item("commitment", "Write a page.", 2, owner="Pria"),
             item("risk", "Lawyers.", None), item("risk", "The date is tight.", None)]
    for notes in (said_then, again):
        asyncio.run(summarize(call, UUID(first), notes, {}))
        found = {row["text"]: row["owner"] for row in outcomes(call, meeting_id=first)}
        assert found == {"The price is 12 dollars.": "", "Write the pricing page.": "Priya"} | (
            {"The date is tight.": ""} if notes is again else {})
    # The meeting itself, and so the notes people copy or download, say the same.
    summary = call.client.get(f"/transport/sessions/{first}", headers=OPERATOR).json()["summary"]
    assert summary["decisions"] == ["The price is 12 dollars."]
    assert summary["action_items"] == [{"task": "Write the pricing page.", "owner": "Priya", "due": None}]


def test_a_long_summary_keeps_its_job(call, monkeypatch):
    monkeypatch.setattr(queue, "RENEW_SECONDS", 0.01)

    async def run():
        async with call.db.transaction() as conn:
            await enqueue(conn, "summary", uuid4())
        job = await claim(call.db, "summary")
        async with call.db.transaction() as conn:
            await conn.execute("UPDATE jobs SET lease_until = now()")
        holding = asyncio.create_task(queue.hold(call.db, job))
        await asyncio.sleep(0.3)
        holding.cancel()
        return await claim(call.db, "summary")

    assert asyncio.run(run()) is None  # Nobody else takes it meanwhile.


def test_a_commitment_is_followed_to_the_pull_request_that_finishes_it(call):
    meeting(call, [item("commitment", "Write the pricing page.", owner="Priya")], ("Priya", "I'll write it."))
    promised, = outcomes(call)
    assert post(call, promised, "/check").status_code == 409  # Nothing is linked yet.
    assert post(call, promised, link="javascript:alert(1)").status_code == 422
    assert post(call, promised).status_code == 422
    linked = post(call, promised, link="https://github.com/acme/site/pull/12").json()
    assert (linked["status"], linked["note"]) == ("open", "Pull request #12 is open")

    # Later, by itself, once an hour has passed.
    call.world.issue = {"state": "closed", "pull_request": {"merged_at": "2026-12-24T10:00:00Z"}}
    service = call.client.app.state.outcomes

    async def due():
        async with call.db.transaction() as conn:
            await conn.execute("UPDATE outcomes SET checked_at = now() - interval '2 hours'")
        return await service.store.due(5)

    assert asyncio.run(service.store.due(5)) == [] and len(asyncio.run(due())) == 1
    done = post(call, promised, "/check").json()
    assert (done["status"], done["note"], done["link"]) == (
        "done", "Pull request #12 was merged", "https://github.com/acme/site/pull/12")
    # The operator knows better than the check.
    assert post(call, promised, status="open").json()["status"] == "open"
    assert asyncio.run(due()) == []
    call.world.issue = {"state": "open", "pull_request": {"merged_at": None}}
    assert post(call, promised, "/check").json()["status"] == "open" and len(asyncio.run(due())) == 1  # Asked to look again.
    assert post(call, promised, link="https://docs.example.com/plan").json()["note"] == ""
    refused = post(call, promised, "/check")
    assert refused.status_code == 409 and "not a GitHub, Linear, or Jira ticket" in refused.json()["detail"]
    assert call.client.delete(f"/transport/outcomes/{promised['id']}", headers=OPERATOR).json() == {"deleted": True}
    assert outcomes(call) == [] and post(call, promised, status="done").status_code == 409


def test_a_ticket_from_a_commitment_waits_for_approval(call):
    first = meeting(call, [item("commitment", "Write the pricing page.", owner="Priya", due="Friday")], ("Priya", "I'll write it."))
    promised, = outcomes(call)
    drafted = post(call, promised, "/ticket").json()
    assert drafted["action_status"] == "awaiting_approval"
    action, = call.client.get("/transport/actions", headers=OPERATOR).json()
    assert (action["meeting_id"], action["status"], action["fields"]["title"]) == (
        first, "awaiting_approval", "Write the pricing page.")
    assert "Due: Friday" in action["fields"]["description"] and "“I'll write it.”\nPriya, in a meeting on" in action["fields"]["description"]
    assert post(call, promised, "/check").json()["detail"] == "The ticket is not made yet. See Approvals"
    # A refused draft is not a ticket, and its reason is not a name.
    assert call.client.post(f"/transport/actions/{action['id']}/approve", headers=OPERATOR, json={}).json()["status"] == "failed"
    assert outcomes(call)[0]["ticket"] == ""

    # Still working on it a week later: the same ticket goes along.
    meeting(call, [item("commitment", "Finish the pricing page.", owner="Priya")], ("Priya", "Still on it."), days_ago=0,
            same=[("N1", "E1")])
    now, = outcomes(call)
    assert (now["text"], now["action_status"], len(now["earlier"])) == ("Finish the pricing page.", "failed", 1)


def test_looking_for_the_work_only_accepts_an_address_that_was_found(call):
    meeting(call, [item("commitment", "Write the pricing page.")], ("Priya", "I'll write it."))
    promised, = outcomes(call)
    steps = [tool_call("find_app_tools", task="find the pricing page ticket"), tool_call("use_app_tool", name="LINEAR_SEARCH", arguments_json="{}")]
    call.world.found = {"issues": [{"url": "https://linear.app/acme/issue/ENG-42/pricing-page", "state": {"name": "Done", "type": "completed"}}]}
    call.world.main = [*steps, said("https://linear.app/acme/issue/ENG-4")]
    assert post(call, promised, "/look").status_code == 409
    call.world.main = [*steps, said("It is https://linear.app/acme/issue/ENG-42/pricing-page.")]
    found = post(call, promised, "/look").json()
    assert (found["status"], found["note"], found["link"]) == (
        "done", "ENG-42 is Done", "https://linear.app/acme/issue/ENG-42/pricing-page")
    assert _was_read("https://acme.atlassian.net/browse/ENG-7", "ENG-7", '"self": "https://acme.atlassian.net/rest/1", "key": "ENG-7"')
    assert not _was_read("https://evil.example/browse/ENG-7", "ENG-7", '"key": "ENG-7"')


def test_an_answer_from_another_meeting_waits_for_the_operator(call):
    call.client.put(f"/transport/sessions/{uuid4()}", json={"meeting_url": LINK}, headers=OPERATOR)
    call.listen()
    call.world.main = [said("I do not know yet.")]
    call.say("OpenMeet, what is our price?")
    call.play(1)
    assert PAST not in json.dumps(call.world.asked[0]["tools"])  # There is no earlier meeting to look at.

    meeting(call, [item("decision", "The price is 10 dollars.")], ("Sam", "Ten dollars."))
    call.world.main = [tool_call(PAST, about="our pricing plan", kind="decision"), said("Last time you agreed on 10 dollars.")]
    call.say("The price should go up.", "Lee")
    call.say("OpenMeet, what did we decide about pricing, and did it change today?")
    assert call.play(1) == floor.HELD["awaiting_approval"]
    result = json.loads(call.world.asked[-1]["messages"][-1]["content"])
    assert result["found"][0]["text"] == "The price is 10 dollars." and result["found"][0]["said_by"] == "Sam"
    assert [item["text"] for item in result["said_in_this_meeting"]] == [
        "OpenMeet, what did we decide about pricing, and did it change today?"]
    turn = call.turn()
    assert (turn["status"], turn["text"]) == ("awaiting_approval", "Last time you agreed on 10 dollars.")
    assert "10 dollars" not in json.dumps(call.spoken)

    # The operator can turn that off.
    call.client.app.state.credentials.saved.past_everyone = True
    call.world.main = [tool_call(PAST, about="pricing", kind="any"), said("You agreed on 10 dollars.")]
    call.say("OpenMeet, what was the price again?")
    assert call.play(1) == "You agreed on 10 dollars."


def test_agents_only_see_meetings_they_were_in(call):
    agent, token = call.add("Dual", "read_only")
    meeting(call, [item("decision", "The price is 10 dollars."), item("commitment", "Write the pricing page.", owner="Priya")],
            ("Sam", "Ten dollars."), days_ago=7, agent=agent)
    other = meeting(call, [item("decision", "The price is 12 dollars."), item("finished", "The page is live.")],
                    ("Lee", "Twelve."), days_ago=1, same=[("N1", "E1")], finished=[("N2", "E2")])
    decision, = call.tool(token, "get_decisions", about="price")["decisions"]
    assert decision["text"] == "The price is 10 dollars." and "Lee" not in json.dumps(decision)
    promised, = call.tool(token, "get_commitments")["commitments"]
    assert promised["status"] == "finished" and "proof" not in promised  # Said in a meeting it was not in.
    assert call.tool(token, "get_commitments", only_open=True) == {"commitments": []}
    assert "You were not in that meeting" in call.tool(token, "get_decisions", meeting_id=other)


@pytest.mark.parametrize(("app", "where", "data", "expected"), [
    ("linear", ("ENG-1",), {"issue": {"state": {"name": "Shipped", "type": "completed"}}}, (True, "ENG-1 is Shipped")),
    ("linear", ("ENG-1",), {"issue": {"state": {"name": "Canceled", "type": "canceled"}}}, (False, "ENG-1 is Canceled")),
    ("linear", ("ENG-1",), {"issue": {"state": {"name": "Done"}}}, (True, "ENG-1 is Done")),
    ("jira", ("ENG-1",), {"fields": {"status": {"name": "Closed", "statusCategory": {"key": "done"}}, "resolution": None}},
     (True, "ENG-1 is Closed")),
    ("jira", ("ENG-1",), {"fields": {"status": {"name": "Closed", "statusCategory": {"key": "done"}},
                                     "resolution": {"name": "Won't Do"}}}, (False, "ENG-1 is Closed")),
    ("jira", ("ENG-1",), {"fields": {"status": {"name": "In Progress", "statusCategory": {"key": "indeterminate"}}}},
     (False, "ENG-1 is In Progress")),
    ("github", ("a", "b", "3"), {"state": "closed", "state_reason": "completed"}, (True, "#3 was closed")),
    ("github", ("a", "b", "3"), {"state": "closed", "state_reason": "not_planned"}, (False, "#3 was closed without doing it")),
    ("github", ("a", "b", "3"), {"state": "closed", "pull_request": {"merged_at": None}},
     (False, "Pull request #3 was closed without merging it")),
    ("linear", ("ENG-1",), {"issue": None, "message": "Not found"}, None),
])
def test_whether_a_ticket_is_finished(tmp_path, app, where, data, expected):
    def provider(request):
        return httpx.Response(200, json={"session_id": "s1", "result_type": "completed", "data": data})

    keys = store(tmp_path, composio_key="c", composio_apps="linear,jira,github")

    def look():
        return with_client(provider, lambda client: progress(Connectors(client, keys), Ticket(app, where)))

    if expected:
        found = look()
        assert (found.finished, found.note) == expected
    else:
        with pytest.raises(Failed, match="did not find ENG-1"):
            look()


def test_which_links_can_be_followed():
    assert ticket("https://github.com/a/b/pull/3#issuecomment-1") == Ticket("github", ("a", "b", "3"))
    assert ticket("https://linear.app/acme/issue/ENG-42/title") == Ticket("linear", ("ENG-42",))
    assert ticket("https://acme.atlassian.net/browse/ENG-42?x=1") == Ticket("jira", ("ENG-42",))
    assert ticket("", "jira", "ENG-42") == Ticket("jira", ("ENG-42",))
    for link in ("https://github.com/a/b", "https://github.com.evil.example/a/b/pull/3", "http://github.com/a/b/pull/3", ""):
        assert ticket(link) is None


def test_a_local_model_without_tools_still_answers(tmp_path):
    asked = []

    def provider(request):
        asked.append("tools" in json.loads(request.content))
        return httpx.Response(400, json={"error": "does not support tools"}) if asked[-1] else httpx.Response(200, json=said("Hello."))

    keys = store(tmp_path, treg_key="t")

    def ask(name):
        return with_client(provider, lambda client: complete(
            client, Endpoint(name, "m", "k", "http://local/v1"), "s", "u", max_tokens=10, timeout=5,
            toolbox=Toolbox(Connectors(client, keys), in_meeting=False)))

    assert ask("custom") == "Hello." and asked == [True, False]
    with pytest.raises(httpx.HTTPStatusError):
        ask("openai")
