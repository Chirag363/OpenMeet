# OpenMeet for Python

```sh
pip install "openmeet @ git+https://github.com/Chirag363/OpenMeet.git#subdirectory=packages/sdk-python"
```

```python
import asyncio
from openmeet import OpenMeet

async def main():
    async with OpenMeet(token="oma_...") as meeting:
        await meeting.join("https://meet.google.com/abc-defg-hij")
        async for question in meeting.questions():
            await question.answer(f"You asked: {question.text}")

asyncio.run(main())
```

Get the token from **Agents** in the console. `questions()` ends when the agent is no longer in the meeting. Answer within 40 seconds. Pass `url` if OpenMeet is not at `http://127.0.0.1:8000/mcp`.

`meeting.say(text)` speaks without being asked, `meeting.context()` returns the latest captions, and `meeting.call(tool, ...)` reaches every other [tool](../../integrations/README.md). A refusal raises `OpenMeetError`.

Pass `on_message` to `questions()` to get private messages from your operator. For work that takes longer than a minute, use `call("report_task", ...)`, then `update_task` and `finish_task`, and pass `on_task` to hear when people change or stop it. [How tasks work](../../integrations/README.md#longer-work)
