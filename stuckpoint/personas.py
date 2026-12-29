"""Who tries the site. Their limits are applied by the tool, not asked of the model."""
import io
import re
import unicodedata
from dataclasses import dataclass

from PIL import Image, ImageFilter

from stuckpoint.coordinates import XY, Convention
from stuckpoint.keyboard import NOT_PRESSED
from stuckpoint.measure import StepRecord
from stuckpoint.text import fold

RECENT_STEPS = 6
THOUGHT_CHARS = 160
OPTIONS_CHARS = 1200


FULL_STEPS = 20  # fewer than this counts as a limit
EXPERIENCE = {
    "low": "You rarely use computers and phones.",
    "medium": "You use computers and phones every day for ordinary things.",
    "high": "You are very used to websites and apps.",
}


@dataclass(frozen=True)
class Persona:
    name: str
    about: str  # for the prompt
    step_limit: int
    blur: float  # Gaussian radius in screenshot pixels
    identity: dict[str, str]
    id: str = ""
    age: int = 0
    description: str = ""  # for the screen
    experience: str = "medium"
    size: str | None = None  # None: whatever the run uses
    builtin: bool = False
    tested: bool = False
    mouse: bool = True

    def limits(self) -> list[str]:
        """What the tool enforces, in words. Everything else is only told to the model."""
        found = []
        if self.blur:
            found.append("sees a blurred screen")
        if not self.mouse:
            found.append("uses only the keyboard, never a mouse")
        if self.step_limit < FULL_STEPS:
            found.append(f"takes {self.step_limit} steps at most")
        if self.size in ("tablet", "phone"):
            found.append("uses a phone screen" if self.size == "phone" else "uses a tablet screen")
        return found

    def view(self, screenshot: bytes) -> bytes:
        """The screenshot as this persona sees it."""
        if not self.blur:
            return screenshot
        image = Image.open(io.BytesIO(screenshot)).convert("RGB")
        out = io.BytesIO()
        image.filter(ImageFilter.GaussianBlur(self.blur)).save(out, "PNG")
        return out.getvalue()


def _identity(first: str, last: str, user: str, address: str, city: str) -> dict[str, str]:
    return {
        "name": f"{first} {last}", "first_name": first, "last_name": last, "username": user,
        "email": f"{user}@example.com", "phone": "0500 000 00 00", "address": f"{address}, {city}",
        "city": city, "postcode": "00000", "card": "0000 0000 0000 0000",
        "card_expiry": "01/40", "card_code": "000", "password": "Fake-Password-1",
        "national_id": "00000000000",
    }


def make_persona(*, id: str, name: str, age: int, description: str, experience: str,
                 blur: float, step_limit: int, size: str | None, mouse: bool = True, **more) -> Persona:
    """A persona from what the user fills in. The fake identity follows from the name."""
    user = unicodedata.normalize("NFKD", fold(name))
    user = re.sub(r"[^a-z]+", ".", "".join(c for c in user if not unicodedata.combining(c))).strip(".")
    return Persona(
        name=name, about=f"You are {name}, {age}. {description} {EXPERIENCE[experience]}"
        + ("" if mouse else " You use only the keyboard, never a mouse."),
        step_limit=step_limit, blur=blur, id=id, age=age, description=description,
        experience=experience, size=size, mouse=mouse,
        identity=_identity(name, "Example", f"{user or 'persona'}.example", "3 Example Street", "Ankara"),
        **more,
    )


NERMIN = Persona(
    "Nermin",
    "You are Nermin, 68. Your eyesight is poor, so small or pale text is hard for you. "
    "You are patient and read what you can before acting.",
    step_limit=20,
    blur=2.5,
    identity=_identity("Nermin", "Example", "nermin.example", "1 Example Street", "Ankara"),
    id="nermin", age=68, description="Low vision, patient", experience="low", builtin=True, tested=True,
)
MERT = Persona(
    "Mert",
    "You are Mert, a student in a hurry. You skim, skip long text and want to finish fast.",
    step_limit=10,
    blur=0,
    identity=_identity("Mert", "Example", "mert.example", "2 Sample Avenue", "Izmir"),
    id="mert", age=20, description="Student in a hurry", experience="high", builtin=True, tested=True,
)
ELIF = make_persona(
    id="elif", name="Elif", age=24, description="Visits the site on a phone", experience="medium",
    blur=0, step_limit=20, size="phone", builtin=True,
)
DENIZ = make_persona(
    id="deniz", name="Deniz", age=35, description="Cannot use a mouse", experience="high",
    blur=0, step_limit=20, size="laptop", builtin=True, mouse=False,
)
PERSONAS = (NERMIN, MERT, ELIF, DENIZ)  # ready-made; the user's own are in store.py
USUAL = ("nermin", "mert")  # who takes part unless the user chooses

RULES = """You are using a website in a browser. All you know about the page is the picture you get.
Pick exactly one next action:
- click: press the point {place}
- type: put text into the field at {place} (this also clicks it and replaces what it holds)
- choose: pick an option, given in text, from a list you have just opened with click
- scroll_down, scroll_up, back
- done: you can see on the page that the task has succeeded
- give_up: you do not know how to go on
{rule}
In thought, say in English in one or two short sentences what you see and what bothers you, if anything.
Answer only with JSON."""

# Counting presses of Tab on a picture is beyond the model, so it names the place and the tool does the walking.
KEYBOARD_RULES = """You have no mouse. For click and type, the Tab and arrow keys take you to the point you give, and Enter or Space presses it.
If they cannot take you there, you are told so. Then look for another way that works with the keyboard."""


def build_prompt(
    persona: Persona, task: str, steps: list[StepRecord], convention: Convention = XY
) -> tuple[str, str]:
    """Return the system and user messages. Only recent steps go in, to stay within the context."""
    me = persona.identity
    details = "; ".join(f"{k}: {me[k]}" for k in ("name", "email", "phone", "address"))
    rules = RULES.format(place=convention.place, rule=convention.rule)
    if not persona.mouse:
        rules += "\n" + KEYBOARD_RULES
    system = f"{persona.about}\n{rules}\nWhen a form asks about you, use: {details}."
    lines = [f"Task: {task[:600]}"]
    recent = steps[-RECENT_STEPS:]
    if recent:
        lines.append("What you did so far:" if len(steps) == len(recent) else "What you did last:")
        lines += [_describe(s) for s in recent]
        last = recent[-1].result
        if last and last.target and last.target.options:
            options = " | ".join(last.target.options)[:OPTIONS_CHARS]
            lines.append(f"The list “{last.target.label}” is open. Its options: {options}")
    lines.append("The picture shows the page now. What do you do next?")
    return system, "\n".join(lines)


def _describe(step: StepRecord) -> str:
    if step.kind == "invalid":
        return f"{step.number}. (no action)"
    r = step.result
    label = f" “{r.target.label}”" if r and r.target and r.target.label else ""
    text = f' "{r.typed if step.kind == "type" and r else step.text}"' if step.text else ""
    parts = [f"{step.number}. {step.kind}{label}{text}: {step.thought[:THOUGHT_CHARS]}"]
    if r:
        parts += [f"The page said: {message[:200]}" for message in r.dialogs]
        if r.blocked_url:
            parts.append("That link leads to another site, so you stayed here.")
        if step.kind == "click" and r.target and r.reach not in NOT_PRESSED and (r.intent == "miss" or not r.target.interactive):
            spot = f"“{r.target.label}”" if r.target.label else "a spot that is not a button or link"
            parts.append(f"That click landed on {spot}.")
        if r.repeat:
            parts.append("You had done this before, and it brought nothing new.")
        if r.note:
            parts.append(r.note)
    return " ".join(parts)
