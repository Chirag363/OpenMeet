# OpenMausBot

A bot from [OpenMausBot](https://github.com/milind-soni/OpenMausBot) can take part in a call through OpenMeet. OpenMausBot has no way to listen to a call by itself, so a small program, `bridge.py`, passes questions to the bot's Bot API and its replies back.

> Checked with the real OpenMausBot server and a scripted model, in a simulated call. A real call is still to be done.

## Connect it

1. In OpenMeet's console, open **Agents** and add the bot, with the name people will call it. Start with **Ask me before speaking**. Copy the token.
2. In OpenMausBot, open the bot's settings and switch on **Bot API**. Copy the address and the key.
3. On a computer that reaches both, with [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run this in the OpenMeet folder:

```sh
export OPENMEET_TOKEN=oma_...
export OPENMAUSBOT_BOT_URL=https://your.domain/hooks/api/bots/<botId>/messages
export OPENMAUSBOT_KEY=...
uv run integrations/openmausbot/bridge.py
```

Set `OPENMEET_URL` too if OpenMeet is not at `http://127.0.0.1:8000/mcp`. Then start the call, and choose the bot under **Bring in an agent** on the call's page. Keep the bridge running.

## Let its team do the work

With an ordinary key, the bot answers only from its instructions and memory. It has no tools and cannot ask its teammates. To have it pass work on, mark the key **Acts as me** on the Bot API card.

> Anyone who holds such a key can make the bot do anything its level allows, and people in the call decide what it is asked. Give the bot an access level that asks you before it sends or changes something.

Then ask for something longer in the call. The bot says who is on it, and OpenMeet lists the work under **Tasks**. The result waits for your yes in OpenMeet before it is said, since it may draw on your files and apps. [Which bots to make](../team.md)

## Limits

- OpenMausBot takes ten calls a minute for each key. The bridge looks at work under way every 12 seconds.
- Approvals for the bot's own actions are given in OpenMausBot. The task then shows **Waiting for your yes in OpenMausBot**.
- Stopping a task in OpenMeet takes it off the list, but does not stop the bot. Stop it in OpenMausBot.
- Work with no result after two hours is marked as failed. If the bridge restarts, results of work under way stay in OpenMausBot.
