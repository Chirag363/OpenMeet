# OpenDual

[OpenDual](https://github.com/Chirag363/OpenDual) knows OpenMeet. Once connected, it listens during a call by itself, answers when someone says its name, and writes notes when the call ends. There is nothing to prompt.

> Checked with the real OpenDual host against a simulated call. A real call is still to be done, using the checklist below.

## Connect it

1. In OpenMeet's console, open **Agents** and add:

   | Field | Value |
   | --- | --- |
   | Name | What people will call it, such as `OpenDual` |
   | Speaks for | Your name |
   | What may it do? | **Ask me before speaking** for a first try, or **Act on its own** |
   | Who may see what it says? | **The call** |

2. The console shows an **Address** and a **Token**. The token is shown once. If you lost it, choose the key button beside the agent to get a new one.
3. In OpenDual, open **Settings → MCP servers**, click **OpenMeet**, and paste both.

If OpenDual runs on the same computer, the address is `http://127.0.0.1:8000/mcp`. Anywhere else it must start with `https`. [Let an agent on another machine in](../../docs/operations.md#agent-gateway)

Without the desktop app, put this in `tools.json` in OpenDual's data folder and restart it:

```json
{
  "servers": {
    "openmeet": { "url": "http://127.0.0.1:8000/mcp", "headers": { "Authorization": "Bearer oma_..." } }
  }
}
```

## Use it

- **From OpenDual:** ask "join https://meet.google.com/abc-defg-hij, it's the budget review". This needs **Act on its own** and **The call**.
- **From OpenMeet:** start the call as usual, then choose OpenDual under **Bring in an agent** on the call's page.

Each call gets its own chat in OpenDual, with every question, answer, and the notes.

| What waits for you | Where |
| --- | --- |
| Everything it wants to say, with **Ask me before speaking** | On the call's page in OpenMeet |
| An answer that draws on your apps, files, or memory, whatever you chose | On the call's page in OpenMeet |
| Work that changes or sends something | In OpenDual |

## Longer work

When someone asks for something longer, your Dual says who is on it, gives it to the bot whose job it is, and goes on listening. OpenMeet lists it under **Tasks** with that bot's name. People can ask how it is going, change it, or stop it, in the call or in the console. The bot asks you in OpenDual before it changes or sends anything. This needs an OpenDual with bots for the work. [Which bots to make](../team.md)

OpenDual must be running for the whole call. If it restarts, it carries on in the same chat.

## Checklist for a real call

- [ ] OpenDual joins, and the console shows it under **Agents in this call**
- [ ] Say "OpenDual, give us an update". It answers aloud, starting with "OpenDual, for" and your name
- [ ] Ask it something only your mail or notes can answer. It says it will come back, and the answer waits for you in the console
- [ ] With a bot in OpenDual that writes tickets, say "OpenDual, turn that into tickets". It says who is on it, answers another question meanwhile, and the work shows under **Tasks**
- [ ] Say "OpenDual, stop" while it talks. It goes quiet
- [ ] Add a second agent such as [Claude Code](../README.md#claude-code) to the same call. No second bot appears, and they take turns
- [ ] End the call. The notes appear in the call's chat in OpenDual
