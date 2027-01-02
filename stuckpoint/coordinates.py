"""How each model writes a place on the picture.

Qwen and Gemini count from 0 to 1000 whatever the picture's size. They differ in the order. Google
documents [y, x] for its models, so asking them for x first would risk swapped clicks. OpenAI and
Anthropic document pixels for theirs, and Anthropic advises against 0 to 1000. The way is never
guessed from the numbers: a reply in the wrong shape is an invalid reply.
"""
import json
import re
from dataclasses import dataclass, replace

from stuckpoint.actions import REPLY_SCHEMA


@dataclass(frozen=True)
class Convention:
    name: str
    place: str  # how the prompt names the place
    rule: str
    schema: dict
    size: tuple[int, int] | None = None  # of the picture, where it matters

    def at(self, width: int, height: int) -> "Convention":
        """The same convention for a picture of this size."""
        if self.name != "pixels":
            return self
        return replace(self, rule=PIXEL_RULE.format(width=width, height=height), size=(width, height))

    def to_xy(self, reply: str) -> str:
        """The reply with x and y from 0 to 1000, which is what the rest of the tool reads."""
        if self.name == "xy":
            return reply
        if self.name == "pixels":
            return self._from_pixels(reply)
        try:
            data = json.loads(reply)
            y, x = data.pop("point")
        except (ValueError, KeyError, TypeError, AttributeError):
            x = y = None
        if not isinstance(x, int) or not isinstance(y, int):
            return "a reply without a readable point"
        return json.dumps({**data, "x": x, "y": y}, ensure_ascii=False)

    def _from_pixels(self, reply: str) -> str:
        try:
            data = json.loads(reply)
            x, y = data["x"], data["y"]
        except (ValueError, KeyError, TypeError):
            return reply  # whoever reads it says what is wrong
        if type(x) is not int or type(y) is not int:
            return reply
        width, height = self.size
        if not (0 <= x <= width and 0 <= y <= height):
            return f"a place outside the picture: {x}, {y}"
        return json.dumps({**data, "x": round(x * 1000 / width), "y": round(y * 1000 / height)}, ensure_ascii=False)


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
PIXEL_RULE = (
    'The picture is {width} pixels wide and {height} pixels high. x and y are pixels in it, '
    'counted from its top left corner.\n'
    'Use 0 and "" for anything the action does not need.'
)
PIXELS = Convention("pixels", "x, y", PIXEL_RULE, REPLY_SCHEMA)  # needs at() before it is used


def convention_of(model: str) -> Convention:
    """By the model's family, because one provider may offer them all."""
    if "gemini" in model.lower():
        return YX
    if re.search(r"(^|/)(claude|gpt|chatgpt|o\d)", model.lower()):
        return PIXELS
    return XY
