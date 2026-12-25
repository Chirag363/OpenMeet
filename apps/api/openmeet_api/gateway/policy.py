"""What an outside agent may do, from two questions: what can it change, and who may see the result?"""

from typing import Literal

from openmeet_api.harness import TurnStatus


Risk = Literal["read_only", "draft_write", "sensitive_write"]
Visibility = Literal["private_only", "call_shareable"]
LEVELS: list[Risk] = ["read_only", "draft_write", "sensitive_write"]

# For each action: the least an agent must be allowed, and whether people in the call would notice.
ACTIONS: dict[str, tuple[Risk, bool]] = {
    "read": ("read_only", False),
    "request_to_speak": ("draft_write", False),
    "message_operator": ("read_only", False),
    "report_task": ("read_only", False),  # Only the operator sees it, unless the agent may speak freely.
    "draft_action": ("draft_write", False),  # The operator still approves each one.
    "show_work": ("draft_write", True),  # So does this.
    "speak": ("sensitive_write", True),
    "share_screen": ("sensitive_write", True),
    "send_bot": ("sensitive_write", True),
}


class Refused(Exception):
    """The message is shown to the agent."""


def allows(risk: Risk, visibility: Visibility, action: str) -> bool:
    needed, noticed = ACTIONS[action]
    return LEVELS.index(risk) >= LEVELS.index(needed) and (visibility == "call_shareable" or not noticed)


def first_status(risk: Risk, visibility: Visibility) -> TurnStatus:
    """Where something the agent wants to say goes first."""
    if visibility == "private_only":
        return "private"
    return "queued" if risk == "sensitive_write" else "awaiting_approval"
