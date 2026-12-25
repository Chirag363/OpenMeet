"""Longer work in the background: the main agent hands it out, keeps answering, and nothing goes live unapproved."""

import json
import threading
import time
from uuid import UUID, uuid4

import httpx
import pytest

from openmeet_api.core.credentials import ProviderKeys
from openmeet_api.features.agent.assistant import Assistant
from openmeet_api.features.tasks import tasks as service
from openmeet_api.features.tasks.store import CODE_PER_MEETING
from openmeet_api.features.tasks.tasks import spoken
from test_actions import actions, approve, said
from test_connectors import call as tool_call, store
from test_gateway import LINK, Call, start
from test_transport import OPERATOR


RUNNER = {"Authorization": "Bearer runner-token"}
RESULT = "I compared three hosts, and Fly is the cheapest.\n\nFly 5 dollars, Render 7, Heroku 9."


class World:
    """The AI provider, a web search, and Composio. The main agent and the background agents each have a script."""

    def __init__(self):
        self.main, self.work, self.asked, self.worked = [], {}, [], []
        self.hold = threading.Event()
        self.hold.set()

    def __call__(self, request):
        body = json.loads(request.content)
        if request.url.host == "treg.to":
            return httpx.Response(200, json={"output": {"results": [{"title": "Fly pricing"}]}})
        if not request.url.path.endswith("/chat/completions"):
            return httpx.Response(200, json={"result_type": "completed", "data": {"messages": ["Dana is leaving"]},
                                             "session_id": "s1"})
        system = body["messages"][0]["content"]
        if system.startswith("You are OpenMeet"):
            self.asked.append(body)
            return httpx.Response(200, json=self.main.pop(0))
        name = system.split(",")[0].removeprefix("You are ")
        self.worked.append(body)
        reply = self.work[name].pop(0)
        return reply if isinstance(reply, httpx.Response) else httpx.Response(
            200, json=reply | {"usage": {"total_tokens": 1000}})


@pytest.fixture
def world():
    return World()


@pytest.fixture
def call(db, monkeypatch, world, tmp_path):
    monkeypatch.setenv("OPENMEET_CREDENTIALS_FILE", str(tmp_path / "keys"))
    monkeypatch.setenv("OPENMEET_RUNNER_TOKEN", "runner-token")
    monkeypatch.setattr(service, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(service, "WAITS", (0.01,))
    client, provider, heard = start(monkeypatch, db)
    with client:
        state = client.app.state
        state.credentials.cipher = store(tmp_path / "other").cipher
        state.credentials.saved = ProviderKeys(
            gemini_key="k", chat_provider="gemini", treg_key="t", treg_in_meetings=True, composio_key="c",
            composio_apps="gmail,linear", composio_in_meetings=True, linear_team="Engineering")
        fake = httpx.AsyncClient(transport=httpx.MockTransport(world))
        state.http = state.connectors.client = fake
        state.floor.agent = Assistant(fake, state.credentials, state.connectors, None, state.actions, state.tasks)
        client.put(f"/transport/sessions/{uuid4()}", json={"meeting_url": LINK}, headers=OPERATOR)
        call = Call(client, provider, heard)
        call.listen()
        yield call


def tasks(call):
    return call.client.get(f"/transport/tasks?meeting_id={call.session_id}", headers=OPERATOR).json()


def task(call, status):
    """The only task, once it is in this state."""
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        found, = tasks(call)
        if found["status"] == status:
            return found
        time.sleep(0.01)
    raise AssertionError(found)


def post(call, path, **body):
    return call.client.post(f"/transport/{path}", headers=OPERATOR, json=body or None)


def give(agent="Research", title="Compare hosts", request="Compare Fly, Render, and Heroku."):
    return tool_call("start_task", agent=agent, title=title, request=request)


def test_the_meeting_goes_on_while_an_agent_works(call, world):
    world.work = {"Research": [tool_call("web_search", query="hosting prices"), tool_call("ask_people", question="Which region?"),
                               said(RESULT)]}
    world.main = [give(), said("I'll compare the three hosts and come back to you.")]
    call.say("We need somewhere to run this.", "Priya")
    call.say("OpenMeet, compare Fly, Render, and Heroku for us.", "Priya")
    assert call.play(1) == "I'll compare the three hosts and come back to you."
    offered = {item["function"]["name"]: item["function"] for item in world.asked[0]["tools"]}
    agents = offered["start_task"]["parameters"]["properties"]["agent"]
    assert agents["enum"] == ["Research", "Work apps"]  # The website agent needs the coding service.
    assert "start_new_agent" in offered and "change_task" not in offered

    # The question is said aloud, and whoever answers does it through the main agent.
    waiting = task(call, "waiting")
    assert (waiting["asked_by"], waiting["agent"], waiting["runner"]) == ("Priya", "Research", "openmeet")
    assert call.play(1) == "A question about Compare hosts. Which region? To answer, start with OpenMeet."
    context = json.loads(world.worked[0]["messages"][1]["content"])
    assert context["request"] == "Compare Fly, Render, and Heroku." and len(context["captions"]) == 2
    assert {item["function"]["name"] for item in world.worked[0]["tools"]} == {
        "web_search", "find_app_tools", "use_app_tool", "ask_people"}  # It cannot start agents or draft anything.

    world.main = [tool_call("change_task", task="T1", text="Europe"), said("Passed on.")]
    call.say("OpenMeet, Europe please.")
    assert call.play(2) in ("Passed on.", "I compared three hosts, and Fly is the cheapest.")
    known = json.loads(world.asked[2]["messages"][1]["content"])["tasks"]
    assert (known[0]["task"], known[0]["latest"]) == ("T1", "Which region?")
    done = task(call, "done")
    assert "Europe" in world.worked[-1]["messages"][-1]["content"]
    assert done["result"] == f"{RESULT}\n\nUsed: Web search" and done["tokens"] == 3000
    assert [item["kind"] for item in done["log"]] == ["progress", "question", "answer"]
    assert done["log"][0]["text"] == "Searched the web for “hosting prices”"

    world.main = [said("It is finished: Fly is the cheapest.")]
    call.say("OpenMeet, how is that comparison going?")
    assert call.play(1) == "It is finished: Fly is the cheapest."
    assert json.loads(world.asked[-1]["messages"][1]["content"])["tasks"][0]["status"] == "finished"


def test_drafts_from_a_task_wait_for_approval(call, world):
    draft = tool_call("create_issue", app="linear", title="Fix login", description="It loops.", assignee="")
    world.work = {"Work apps": [draft, said("I drafted one ticket. It waits for approval.")]}
    world.main = [give("Work apps", "File tickets"), said("I'll file those.")]
    call.say("OpenMeet, file a ticket for each bug we talked about.")
    assert call.play(2) == "I drafted one ticket. It waits for approval."
    done, (action,) = task(call, "done"), actions(call)
    assert (action["agent"], action["status"], done["drafts"]) == ("Work apps", "awaiting_approval", 1)
    assert "web_search" not in {item["function"]["name"] for item in world.worked[0]["tools"]}
    assert post(call, f"actions/{action['id']}/reject").status_code == 200
    assert tasks(call)[0]["drafts"] == 0

    # Asking for more starts it again, and it knows what it has done.
    world.work = {"Work apps": [said("Nothing else to file.")]}
    assert post(call, f"tasks/{done['id']}/change", text="Also check the signup page").json()["status"] == "queued"
    assert call.play(1) == "Nothing else to file."
    again = json.loads(world.worked[-1]["messages"][1]["content"])
    assert again["drafted"][0]["status"] == "rejected" and again["so_far"][-1]["text"] == "Also check the signup page"
    assert again["earlier_result"].startswith("I drafted one ticket.")


def test_what_it_read_in_private_apps_is_not_said_aloud(call, world, monkeypatch):
    found = tool_call("use_app_tool", name="GMAIL_FETCH_EMAILS", arguments_json="{}")

    async def looked_up(self, task):
        self.found["GMAIL_FETCH_EMAILS"] = "gmail"
        return {"tools": []}

    monkeypatch.setattr("openmeet_api.features.connectors.tools.Toolbox._find_app_tools", looked_up)
    world.work = {"Research": [tool_call("find_app_tools", task="mail"), found, said("Dana is leaving in May.")]}
    world.main = [give(title="Check the mail"), said("On it.")]
    call.say("OpenMeet, check the mail about the team.")
    assert call.play(2) == "Check the mail is finished. I've passed on the result privately."
    done = task(call, "done")
    assert done["private"] and "Dana" in done["result"]

    world.main = [said("It is finished. The operator has the result.")]
    call.say("OpenMeet, what did you find?")
    assert call.play(1) and "Dana" not in json.dumps(world.asked[-1]["messages"])
    # The operator can still have it read out.
    held = call.turn()
    assert (held["status"], held["text"]) == ("awaiting_approval", "Dana is leaving in May.")
    assert not any("Dana" in text for text in call.spoken)
    call.decide("approve", held)
    assert call.play(1) == "Dana is leaving in May."


def test_a_temporary_agent_gets_no_more_than_the_operator_allowed(call, world):
    crew = call.client.get("/transport/specialists", headers=OPERATOR).json()
    pattern = crew["specialists"][-1]
    assert pattern["kind"] == "temporary" and crew["coder_ready"] is False
    fields = {key: value for key, value in pattern.items() if key not in ("id", "kind")}
    assert call.client.put(f"/transport/specialists/{pattern['id']}", headers=OPERATOR,
                           json=fields | {"tools": ["web"], "minutes": 3}).status_code == 200
    assert call.client.delete(f"/transport/specialists/{pattern['id']}", headers=OPERATOR).status_code == 404

    world.work = {"Translator": [said("Here it is in German.")]}
    world.main = [tool_call("start_new_agent", name="Translator", brief="Use formal German.", title="Translate the notice",
                            request="Translate the notice."), said("I'll translate it.")]
    call.say("OpenMeet, translate the notice to German.")
    assert call.play(2) == "Here it is in German."
    assert {item["function"]["name"] for item in world.worked[0]["tools"]} == {"web_search", "ask_people"}
    assert "Use formal German." in world.worked[0]["messages"][0]["content"]
    done = task(call, "done")
    assert done["temporary"]

    kept = post(call, f"tasks/{done['id']}/keep")
    assert kept.status_code == 201 and (kept.json()["name"], kept.json()["tools"]) == ("Translator", ["web"])
    assert post(call, f"tasks/{done['id']}/keep").status_code == 409  # The name is taken.
    call.client.put(f"/transport/specialists/{pattern['id']}", headers=OPERATOR, json=fields | {"enabled": False})
    world.main = [said("Sure.")]
    call.say("OpenMeet, can you do more?")
    assert call.play(1)
    offered = {item["function"]["name"]: item["function"] for item in world.asked[-1]["tools"]}
    assert "start_new_agent" not in offered
    assert "Translator" in offered["start_task"]["parameters"]["properties"]["agent"]["enum"]


def test_limits_stop_and_trying_again(call, world):
    busy = httpx.Response(503, json={"error": {"message": "Overloaded"}})
    world.work = {"Research": [busy, busy]}
    world.main = [give(), said("On it.")]
    call.say("OpenMeet, compare the hosts.")
    assert call.play(2) == "I could not finish Compare hosts. The reason is in the console."
    failed = task(call, "failed")
    assert "Overloaded" in failed["result"]
    assert post(call, f"tasks/{failed['id']}/stop").status_code == 409

    spec = next(item for item in call.client.get("/transport/specialists", headers=OPERATOR).json()["specialists"]
                if item["name"] == "Research")
    world.work = {"Research": [tool_call("ask_people", question="Which one?")]}
    assert post(call, f"tasks/{failed['id']}/retry").json()["status"] == "queued"
    waiting = task(call, "waiting")
    assert call.play(1).startswith("A question about Compare hosts.")
    assert post(call, f"tasks/{waiting['id']}/stop").json()["status"] == "stopped"
    deadline = time.monotonic() + 2
    while call.client.app.state.tasks.running and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not call.client.app.state.tasks.running and tasks(call)[0]["status"] == "stopped"

    # It is told to wrap up once most of its budget is gone, and then has no more tools.
    fields = {key: value for key, value in spec.items() if key not in ("id", "kind")} | {"max_tokens": 10_000}
    call.client.put(f"/transport/specialists/{spec['id']}", headers=OPERATOR, json=fields)
    world.work = {"Research": [tool_call("web_search", query=str(n)) for n in range(8)] + [said("Partly done.")]}
    world.main = [give(title="Second"), said("On it.")]
    call.say("OpenMeet, compare them again.")
    deadline = time.monotonic() + 3
    while len(done := [item for item in tasks(call) if item["title"] == "Second" and item["status"] == "done"]) < 1:
        assert time.monotonic() < deadline, tasks(call)
        time.sleep(0.01)
    assert done[0]["result"].startswith("Partly done.") and done[0]["tokens"] == 9000
    assert "tools" not in world.worked[-1] and world.worked[-1]["messages"][-1]["content"] == service.WRAP_UP


def test_the_coding_service_publishes_only_what_was_approved(call, world):
    crew = call.client.get("/transport/specialists", headers=OPERATOR).json()["specialists"]
    website = next(item for item in crew if item["kind"] == "code")
    fields = {key: value for key, value in website.items() if key not in ("id", "kind")}
    call.client.put(f"/transport/specialists/{website['id']}", headers=OPERATOR,
                    json=fields | {"repository": "acme/site"})

    def runner(path, **body):
        return call.client.post(f"/runner/{path}", headers=RUNNER, json=body)

    assert call.client.post("/runner/claim").status_code == 401
    assert call.client.post("/runner/claim", headers=OPERATOR).status_code == 401
    assert call.client.get("/transport/tasks", headers=RUNNER).status_code == 401
    assert runner("claim").json() is None  # It is there now, so the main agent may use it.

    world.main = [give("Website", "New headline", "Change the headline to Hello."), said("I'll change the headline.")]
    call.say("OpenMeet, change the headline on the website to Hello.")
    assert call.play(1)
    job = runner("claim").json()
    assert (job["repository"], job["request"], job["approved"]) == ("acme/site", "Change the headline to Hello.", False)
    assert runner("claim").json() is None
    path = f"tasks/{job['id']}"
    assert post(call, f"{path}/approve").status_code == 409  # Nothing to approve yet.
    assert runner(path, progress="Editing", state={"branch": "openmeet/x"}).json() == {"status": "running", "news": []}
    post(call, f"{path}/change", text="Make it Hello there")
    assert [item["text"] for item in runner(path).json()["news"]] == ["Make it Hello there"]
    assert runner(path).json()["news"] == []

    # A change it has not heard about sends it back instead of ending it.
    post(call, f"{path}/change", text="And blue")
    ready = {"status": "review", "result": "The headline is ready to look at.", "link": "https://github.com/acme/site/pull/1",
             "preview": "https://preview.example", "state": {"pr": 1, "sha": "abc"}}
    assert runner(f"{path}/finish", **ready).json()["status"] == "queued"
    job = runner("claim").json()
    assert job["log"][-1]["text"] == "And blue" and job["state"] == {"branch": "openmeet/x", "pr": 1, "sha": "abc"}
    assert runner(f"{path}/finish", **ready | {"link": "javascript:alert(1)"}).status_code == 422
    assert runner(f"{path}/finish", **ready).json()["status"] == "review"
    assert call.play(1) == "The headline is ready to look at."
    review = task(call, "review")
    assert (review["link"], review["preview"]) == (ready["link"], ready["preview"])
    assert runner("claim").json() is None

    assert call.client.post(f"/transport/{path}/approve").status_code == 401
    assert post(call, f"{path}/approve").json()["status"] == "queued"
    assert post(call, f"{path}/approve").status_code == 409
    assert runner("claim").json()["approved"] is True
    assert runner(f"{path}/finish", status="done", result="The new headline is live.").json()["status"] == "done"
    assert call.play(1) == "The new headline is live."
    assert runner(f"{path}/finish", status="done", result="Again").json()["status"] == "stopped"


def test_only_a_few_run_at_once_and_abandoned_work_is_taken_up_again(call):
    portal, tasks_service = call.client.portal, call.client.app.state.tasks
    spec = portal.call(tasks_service.specialists.all)[0]
    async def add(number):
        return await tasks_service.store.add(
            meeting_id=None, runner="code", agent_id="openmeet", agent="Research", title=f"Task {number}", request="x",
            in_call=False, limit=20, specialist={**spec, "id": None})

    for number in range(5):
        portal.call(add, number)
    claimed = [portal.call(tasks_service.store.claim, "code", service.AT_ONCE) for _ in range(5)]
    assert [item and item["title"] for item in claimed] == ["Task 0", "Task 1", "Task 2", None, None]

    async def quiet():
        async with tasks_service.store.db.transaction() as conn:
            await conn.execute("UPDATE tasks SET updated_at = now() - interval '5 minutes' WHERE status = 'running'")
        return sorted((item["title"], item["status"]) for item in await tasks_service.store.tidy())

    # The coding service went away. Its work goes back in the queue, but not for ever.
    everyone = [f"Task {number}" for number in range(3)]
    assert portal.call(quiet) == [(title, "queued") for title in everyone]
    for expected in ("queued", "failed"):
        for _ in range(5):
            portal.call(tasks_service.store.claim, "code", 9)
        ended = dict(portal.call(quiet))
        assert {ended[title] for title in everyone} == {expected}


def test_people_in_a_call_can_only_start_a_few_coding_tasks(call):
    portal, tasks_service = call.client.portal, call.client.app.state.tasks
    crew = {item["kind"]: item for item in portal.call(tasks_service.specialists.all)}
    meeting_id = UUID(str(call.session_id))

    async def ask(kind, in_call):
        return await tasks_service.start(crew[kind], "Headline", "Change it", meeting_id=meeting_id, asked_by="Sam",
                                         in_call=in_call, captions=[])

    for _ in range(CODE_PER_MEETING):
        portal.call(ask, "code", True)
    with pytest.raises(service.Refused, match="The owner can start more in the console"):
        portal.call(ask, "code", True)
    assert portal.call(ask, "code", False) and portal.call(ask, "tools", True)


def test_only_the_start_of_a_result_is_said():
    assert spoken("Done, see https://x.test/1 [S1].\n\nLong details") == "Done, see ."
    assert spoken("One. " * 200).endswith("One.") and len(spoken("One. " * 200)) <= 400


def test_an_outside_agent_reports_its_own_work(call, world):
    agent_id, dual = call.add("OpenDual", "sensitive_write")
    _, scout = call.add("Scout", "draft_write")
    for token in (dual, scout):
        call.tool(token, "join_meeting", meeting_url=LINK)
    mine = call.tool(dual, "report_task", title="Update the website", request="Change the headline", request_id="w1")
    assert call.tool(dual, "report_task", title="Update the website", request_id="w1")["task_id"] == mine["task_id"]
    assert call.tool(scout, "report_task", title="Read contracts", worker="Reader")["status"] == "running"
    assert {"Reader, from Scout", "OpenDual"} == {task["agent"] for task in tasks(call)}
    assert "Unknown task" in call.tool(scout, "update_task", task_id=mine["task_id"], progress="Mine now")
    assert call.tool(dual, "update_task", task_id=mine["task_id"], progress="Editing the page")["status"] == "running"

    # OpenMeet can say how it is going, but not what an agent would have needed approval to say.
    world.main = [said("OpenDual is editing the page.")]
    call.say("OpenMeet, how is the website going?")
    assert call.play(1)
    known = json.loads(world.asked[-1]["messages"][1]["content"])["tasks"]
    assert [(item["title"], item["latest"]) for item in known] == [("Update the website", "Editing the page")]
    # OpenDual takes work here, so OpenMeet does not start agents of its own.
    offered = {item["function"]["name"] for item in world.asked[-1]["tools"]}
    assert "hand_over" in offered and "change_task" in offered and "start_task" not in offered

    assert call.tool(dual, "update_task", task_id=mine["task_id"], question="Which headline?")["status"] == "waiting"
    assert post(call, f"tasks/{mine['task_id']}/change", text="Hello there").json()["status"] == "running"
    news = call.tool(dual, "wait_for_question", seconds=2)
    assert news["task_news"] == [{"task_id": mine["task_id"], "title": "Update the website", "status": "running",
                                  "messages": ["Hello there"]}]
    assert "task_news" not in call.tool(dual, "wait_for_question", seconds=0)
    assert "full web address" in call.tool(dual, "finish_task", task_id=mine["task_id"], result="Done", link="javascript:1")

    # It goes on after the agent has left the call.
    call.tool(dual, "leave_meeting")
    assert call.tool(dual, "finish_task", task_id=mine["task_id"], result="The headline is changed.",
                     link="https://site.example")["status"] == "done"
    ended = next(item for item in tasks(call) if item["id"] == mine["task_id"])
    assert (ended["runner"], ended["result"], ended["link"]) == ("agent", "The headline is changed.", "https://site.example")
    assert post(call, f"tasks/{mine['task_id']}/change", text="More").status_code == 409
    other = next(item for item in tasks(call) if item["agent"] == "Reader, from Scout")
    assert post(call, f"tasks/{other['id']}/stop").status_code == 200
    assert call.tool(scout, "wait_for_question", seconds=1)["task_news"][0]["status"] == "stopped"
