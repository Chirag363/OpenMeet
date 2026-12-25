"""What the built-in assistant may do besides looking things up in connected apps."""

import json
from collections.abc import Mapping

from openmeet_api.features.actions.actions import Actions, Asker, Rejected
from openmeet_api.features.connectors.tools import APPS, HandOver, Toolbox, function
from openmeet_api.features.connectors.writes import Failed, Unconfirmed


DRAFTED = "Drafted. Nothing has happened yet: the operator still has to approve it in the console."


async def equip(toolbox: Toolbox, actions: Actions | None, asker: Asker, helpers: Mapping[str, str], *,
                look_only: bool = False) -> Toolbox:
    """Work goes to an outside agent in the call if there is one. Otherwise it is drafted for approval. With
    `look_only` there is no work at all, because nobody asked for any."""
    if helpers:
        async def hand_over(agent: str):
            raise HandOver(next(key for key, name in helpers.items() if name == agent))

        definition = function("hand_over", "Give work to another agent in this call, which does it and replies.",
                              {"agent": {"type": "string", "enum": list(helpers.values())}})
        toolbox.add(definition, hand_over)
        toolbox.hands_over = True
    if actions is None:
        return toolbox

    async def drafted(operation) -> dict:
        try:
            action = await operation
        except Rejected as error:
            return {"error": str(error)}
        return {"status": DRAFTED, "note": action["note"]}

    if not helpers and not look_only:
        people = [person["name"] for person in await actions.people.all()][:100]
        known = f" People you know: {', '.join(people)}." if people else ""
        if trackers := actions.trackers:
            async def create_issue(app: str, title: str, description: str, assignee: str):
                return await drafted(actions.draft_issue(asker, title, description, assignee, app))

            names = ", ".join(f"{app} is {APPS[app]}" for app in trackers)
            toolbox.add(function("create_issue", "Draft a ticket or issue for the operator to approve.", {
                "app": {"type": "string", "enum": trackers,
                        "description": f"{names}. Use {trackers[0]} unless they name another"},
                "title": {"type": "string", "description": "Short and specific"},
                "description": {"type": "string", "description": "What was said about it, for someone who was not there"},
                "assignee": {"type": "string", "description": f"Blank unless they said who should do it.{known}"},
            }), create_issue, "issues")
        if actions.can_message:
            async def message(to: str, text: str):
                return await drafted(actions.draft_message(asker, text, to))

            toolbox.add(function("send_message", "Draft a Slack message for the operator to approve.", {
                "to": {"type": "string", "description":
                       f"A person's name, or a channel such as #general. Blank for the usual channel.{known}"},
                "text": {"type": "string"},
            }), message, "messages")
        toolbox.drafts = bool(trackers or actions.can_message)

    for server in await actions.servers.all():
        for tool in server["tools"]:
            if tool["effect"] == "off" or (tool["effect"] != "read_only" and (helpers or look_only)):
                continue
            _add(toolbox, actions, asker, server["name"], tool, drafted)
    return toolbox


def _add(toolbox: Toolbox, actions: Actions, asker: Asker, server: str, tool: dict, drafted) -> None:
    changes = tool["effect"] != "read_only"

    async def use(arguments_json: str):
        arguments = json.loads(arguments_json or "{}")
        if not isinstance(arguments, dict):
            raise ValueError("Send a JSON object")
        if changes:
            return await drafted(actions.draft_tool(asker, server, tool["name"], arguments))
        # Set before the call, because even an empty or failed result says something.
        toolbox.private |= toolbox.in_meeting and tool["visibility"] == "private_only"
        try:
            result = await actions.servers.call(server, tool["name"], arguments, effect="read_only")
        except (Failed, Unconfirmed) as error:
            return {"error": str(error)}
        toolbox.use(server)
        return {"result": result}

    # Models accept only plain names of up to 64 characters, and two servers can have a tool with the same name.
    plain = "".join(char if char.isascii() and char.isalnum() else "_" for char in f"{server}_{tool['name']}")
    name = plain[:60]
    while toolbox.has(name):
        name = f"{name[:55]}_{len(toolbox.definitions)}"
    toolbox.add(function(
        name,
        f"{server}: {tool['description'] or tool['name']}"
        + (" Drafts it for the operator to approve." if changes else ""),
        {"arguments_json": {"type": "string",
                            "description": f"A JSON object matching this schema: {json.dumps(tool['schema'])[:3000]}"}},
    ), use, "servers")
    toolbox.drafts |= changes
