"""The actions a persona can ask for, and how a model reply becomes one."""
import json
from dataclasses import dataclass

POINT_ACTIONS = {"click", "type"}
ACTIONS = POINT_ACTIONS | {"choose", "scroll_down", "scroll_up", "back", "done", "give_up"}

REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "thought": {"type": "string"},
        "action": {"type": "string", "enum": sorted(ACTIONS)},
        "x": {"type": "integer"},
        "y": {"type": "integer"},
        "text": {"type": "string"},
    },
    "required": ["thought", "action", "x", "y", "text"],
    "additionalProperties": False,
}


class InvalidReply(ValueError):
    """The model's reply cannot be turned into an action."""


@dataclass(frozen=True)
class Action:
    """x and y run from 0 to 1000 across the screenshot's width and height."""

    kind: str
    thought: str
    x: int = 0
    y: int = 0
    text: str = ""


def parse_reply(reply: str) -> Action:
    try:
        data = json.loads(reply)
    except (TypeError, ValueError) as e:
        raise InvalidReply(f"not JSON: {e}") from e
    if not isinstance(data, dict):
        raise InvalidReply("not a JSON object")
    kind, thought, text = data.get("action"), data.get("thought", ""), data.get("text") or ""
    if not isinstance(kind, str) or kind not in ACTIONS:
        raise InvalidReply(f"unknown action: {kind!r}")
    if not isinstance(thought, str) or not isinstance(text, str):
        raise InvalidReply("thought and text must be strings")
    if kind in ("type", "choose") and not text:
        raise InvalidReply(f"{kind} needs text")
    if kind == "choose":
        return Action(kind, thought, text=text)
    if kind not in POINT_ACTIONS:
        return Action(kind, thought)
    x, y = data.get("x"), data.get("y")
    for value in (x, y):
        if type(value) is not int or not 0 <= value <= 1000:
            raise InvalidReply(f"coordinate outside 0-1000: {value!r}")
    return Action(kind, thought, x, y, text if kind == "type" else "")
