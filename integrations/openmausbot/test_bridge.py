"""Run: uv run --no-project --with-editable ./packages/sdk-python python integrations/openmausbot/test_bridge.py"""

import asyncio
import json

import bridge
import httpx2
from openmeet import OpenMeetError, Question


class Meeting:
    """OpenMeet as the bridge sees it: what it was told, in order."""

    def __init__(self):
        self.calls, self.news = [], {}

    async def call(self, tool, **values):
        self.calls.append((tool, values))
        if tool == "report_task":
            return {"task_id": f"task of {values['request_id']}", "title": values["title"], "status": "running"}
        if tool == "update_task":
            return {"task_id": values["task_id"], "title": "", "status": "running"} | self.news.pop(values["task_id"], {})
        if tool == "request_to_speak" and values["text"] == "Refused":
            raise OpenMeetError("Nobody is waiting for that answer any more.")
        return {}

    async def say(self, text, sources=(), question_id=None):
        return await self.call("request_to_speak", text=text, question_id=question_id)

    def named(self, tool):
        return [values for name, values in self.calls if name == tool]


class MausBot:
    """Its Bot API. `script` has the answer to each message, and `threads` what a later look at one gives."""

    def __init__(self, *script):
        self.script, self.threads, self.sent = list(script), {}, []

    def __call__(self, request):
        assert request.headers["authorization"] == "Bearer key"
        if request.method == "GET":
            status, body = self.threads[request.url.params["thread"]]
        else:
            self.sent.append(json.loads(request.content))
            status, body = self.script.pop(0)
        return httpx2.Response(status, json=body)


def start(*script):
    bot, meeting = MausBot(*script), Meeting()
    url = "http://bot.test/hooks/api/bots/b1/messages"
    return bot, meeting, bridge.Bridge(meeting, bridge.Bot(url, "key", httpx2.MockTransport(bot)))


def asked(meeting, number, text):
    return Question(number, text, [{"at": 1, "speaker": "Sam", "text": "We ship on Friday."}], meeting)


async def quick_answers_share_a_thread():
    bot, meeting, link = start((200, {"reply": "Friday.", "thread": "t1"}), (200, {"reply": "Refused", "thread": "t1"}),
                               (502, {"error": "no"}))
    for number in ("q1", "q2", "q3"):
        await link.question(asked(meeting, number, "When do we ship?"))
    assert "Sam: We ship on Friday." in bot.sent[0]["message"] and "thread" not in bot.sent[0]
    assert bot.sent[1]["thread"] == "t1"
    assert [(item["text"], item["question_id"]) for item in meeting.named("request_to_speak")] == [
        ("Friday.", "q1"), ("Refused", "q2"), (bridge.CANNOT, "q3")]
    assert not link.jobs


async def longer_work_goes_on_in_its_own_thread():
    said = "WORKING: Mara is updating the headline."
    bot, meeting, link = start((200, {"reply": said, "thread": "t1"}), (200, {"reply": "Yes.", "thread": "t2"}),
                               (202, {"status": "working", "thread": "t1"}))
    await link.question(asked(meeting, "q1", "Change the headline"))
    await link.question(asked(meeting, "q2", "Are you there?"))
    assert "thread" not in bot.sent[1]  # The first thread is busy, and the call goes on.
    assert [item["text"] for item in meeting.named("request_to_speak")] == ["Mara is updating the headline.", "Yes."]
    [job] = link.jobs
    assert meeting.named("report_task")[0]["title"] == "Change the headline"

    bot.threads["t1"] = 200, {"reply": said, "thread": "t1"}  # The teammate is still at it.
    await link._look(job)
    bot.threads["t1"] = 202, {"status": "needs_approval", "thread": "t1"}
    meeting.news[job.task_id] = {"messages": ["Make it blue"]}
    await link._look(job)
    await link._look(job)
    assert [item.get("progress") for item in meeting.named("update_task")] == [
        "The bot is on it", "Waiting for your yes in OpenMausBot", None]
    bot.threads["t1"] = 200, {"reply": f"{said}\nThe headline is red.", "thread": "t1"}
    await link._look(job)  # A change was asked for, so this is not the result yet.
    assert "Make it blue" in bot.sent[2]["message"] and bot.sent[2]["thread"] == "t1" and not job.changes
    bot.threads["t1"] = 200, {"reply": "The headline is blue.", "thread": "t1"}
    await link._look(job)
    assert not link.jobs
    [ended], spoken = meeting.named("finish_task"), meeting.named("request_to_speak")[-1]
    assert (ended["result"], ended["failed"], ended["private"]) == ("The headline is blue.", False, True)
    assert (spoken["text"], spoken["private"]) == ("The headline is blue.", True)


async def private_messages_stay_private_and_stopped_work_is_dropped():
    bot, meeting, link = start((202, {"status": "working", "thread": "t1"}), (202, {"status": "working", "thread": "t2"}),
                               (409, {"status": "working"}), (200, {"reply": "Hi.", "thread": "t3"}))
    await link.message("Check the budget")
    await link.question(asked(meeting, "q1", "Look it up"))
    first, second = link.jobs
    assert [item["private"] for item in meeting.named("report_task")] == [True, False]
    bot.threads["t1"] = 200, {"reply": "The budget is fine.", "thread": "t1"}
    await link._look(first)
    assert [item["text"] for item in meeting.named("message_operator")] == [bridge.LATER, "The budget is fine."]
    assert [item["text"] for item in meeting.named("request_to_speak")] == [bridge.LATER]
    await link.news({"task_id": second.task_id, "status": "stopped"})
    assert not link.jobs and "stop it in OpenMausBot" in meeting.named("message_operator")[-1]["text"]
    link.thread = "t2"  # Busy, so the question starts a new thread.
    await link.question(asked(meeting, "q2", "Hello?"))
    assert "thread" not in bot.sent[-1] and link.thread == "t3"


async def work_without_a_result_ends():
    bot, meeting, link = start((202, {"status": "working", "thread": "t1"}))
    await link.question(asked(meeting, "q1", "Look it up"))
    [job] = link.jobs
    bot.threads["t1"] = 404, {"error": "no such thread"}
    await link._look(job)
    assert link.jobs == [job]
    job.since -= bridge.GIVE_UP + 1
    await link._look(job)
    assert not link.jobs and meeting.named("finish_task")[0]["failed"]


for check in (quick_answers_share_a_thread, longer_work_goes_on_in_its_own_thread,
              private_messages_stay_private_and_stopped_work_is_dropped, work_without_a_result_ends):
    asyncio.run(check())
    print(f"ok  {check.__name__.replace('_', ' ')}")
