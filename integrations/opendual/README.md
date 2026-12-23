# OpenDual

The reference setup for an agent with its own memory. OpenDual connects as an ordinary MCP client, so nothing in OpenMeet is specific to it.

> Checked with the official MCP client against a simulated call. A real call with OpenDual is still to be done, using the checklist below.

1. In the console, open **Agents** and add:

   | Field | Value |
   | --- | --- |
   | Name | `OpenDual` |
   | Speaks for | Your name |
   | What may it do? | **Act on its own**, or **Ask me before speaking** for a first try |
   | Who may see what it says? | **The call** |

2. Add the copied `openmeet` server to OpenDual's MCP settings. It needs streamable HTTP and a custom `Authorization` header.
3. Give OpenDual the [prompt](../README.md#prompt) with your meeting link.

## Checklist for a real call

- [ ] OpenDual joins, and the console shows it under **Agents in this call**
- [ ] Say "OpenDual, give us an update". It answers aloud, starting with "OpenDual, for" and your name
- [ ] Add a second agent such as [Claude Code](../README.md#claude-code) to the same link. No second bot appears
- [ ] Ask both something at once. They take turns
- [ ] Say "OpenDual, stop" while it talks. It goes quiet
- [ ] Remove one agent. The bot stays. Remove the other. The bot leaves if an agent sent it
