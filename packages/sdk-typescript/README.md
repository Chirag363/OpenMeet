# OpenMeet for TypeScript

Not on npm yet. Build it from this folder, then install it in your project:

```sh
npm install && npm pack
npm install /path/to/openmeet-0.1.0.tgz
```

```ts
import { OpenMeet } from "openmeet";

const meeting = await OpenMeet.connect("oma_...");
await meeting.join("https://meet.google.com/abc-defg-hij");
for await (const question of meeting.questions()) {
  await question.answer(`You asked: ${question.text}`);
}
await meeting.close();
```

Get the token from **Agents** in the console. `questions()` ends when the agent is no longer in the meeting. Answer within 40 seconds. Pass a second argument to `connect` if OpenMeet is not at `http://127.0.0.1:8000/mcp`.

`meeting.say(text)` speaks without being asked, `meeting.context()` returns the latest captions, and `meeting.call(tool, args)` reaches every other [tool](../../integrations/README.md). A refusal throws `OpenMeetError`.

Pass `{ onMessage }` to `questions()` to get private messages from your operator. For work that takes longer than a minute, use `call("report_task", ...)`, then `update_task` and `finish_task`, and pass `onTask` to hear when people change or stop it. [How tasks work](../../integrations/README.md#longer-work)
