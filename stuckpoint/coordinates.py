"""How each model writes a place on the picture.

Both count from 0 to 1000 whatever the picture's size. They differ in the order. Google documents
[y, x] for its models, so asking them for x first would risk swapped clicks. The order is never
guessed from the numbers: a reply in the wrong shape is an invalid reply.
"""
import json
from dataclasses import dataclass

from stuckpoint.actions import REPLY_SCHEMA


@dataclass(frozen=True)
class Convention:
    name: str
    place: str  # how the prompt names the place
    rule: str
    schema: dict

    def to_xy(self, reply: str) -> str:
        """The reply with x and y, which is what the rest of the tool reads."""
        if self.name == "xy":
            return reply
        try:
            data = json.loads(reply)
            y, x = data.pop("point")
        except (ValueError, KeyError, TypeError, AttributeError):
            x = y = None
        if not isinstance(x, int) or not isinstance(y, int):
            return "a reply without a readable point"
        return json.dumps({**data, "x": x, "y": y}, ensure_ascii=False)


def _point_schema() -> dict:
    fields = {k: v for k, v in REPLY_SCHEMA["properties"].items() if k not in ("x", "y")}
    fields["point"] = {
        "type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2,
        "description": "[y, x], both from 0 to 1000",
    }
    return {**REPLY_SCHEMA, "properties": fields, "required": ["thought", "action", "point", "text"]}


XY = Convention(
    "xy", "x, y",
    'x runs from 0 (left edge) to 1000 (right edge), y from 0 (top edge) to 1000 (bottom edge).\n'
    'Use 0 and "" for anything the action does not need.',
    REPLY_SCHEMA,
)
YX = Convention(
    "yx", "[y, x]",
    'point is [y, x]: y runs from 0 (top edge) to 1000 (bottom edge), x from 0 (left edge) to 1000 (right edge).\n'
    'Use [0, 0] and "" for anything the action does not need.',
    _point_schema(),
)
