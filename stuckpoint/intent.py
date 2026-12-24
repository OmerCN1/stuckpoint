"""Compares what a persona said it would press with what was really under the pointer.

The model sometimes names the right control and points somewhere else. The site is not to
blame for that. Only the words of the thought are used, and only controls that are on screen.
"""
import re
from difflib import SequenceMatcher

from stuckpoint.text import fold

# An opening quote never follows a letter, so the apostrophe in "Ayşe'nin" is not one.
QUOTED = re.compile(r"""(?<!\w)['"“‘«]([^'"“”‘’«»]{2,60})['"”’»]""")
ALIKE = 0.8  # blurred text is misread by a letter or two
SHORTEST = 3  # letters in a label that is looked for outside quotes


def compare(thought: str, hit: str, hit_text: str, controls: list[str]) -> tuple[str, str]:
    """Return "match", "miss" or "unsure", and the control that was wanted.

    `hit` is the label of the control that was pressed, or empty if it was none; `hit_text` is
    the text at that spot. `controls` are the labels of the controls on screen.
    """
    quotes = [fold(q) for q in QUOTED.findall(thought)]
    said = fold(thought)
    if hit and _named(hit, quotes, said):
        return "match", hit
    for label in sorted(set(filter(None, controls)), key=lambda c: _place(c, quotes, said)):
        if label != hit and _named(label, quotes, said):
            if not hit and fold(hit_text).startswith(fold(label)):
                return "unsure", ""  # this text carries the same name as that control
            return "miss", label
    if not hit and hit_text and _named(hit_text, quotes, ""):
        return "match", hit_text
    return "unsure", ""


def _named(label: str, quotes: list[str], said: str) -> bool:
    label = fold(label)
    if any(label == q or label.startswith(q) or SequenceMatcher(None, label, q).ratio() >= ALIKE for q in quotes):
        return True
    return len(label) >= SHORTEST and bool(re.search(rf"(?<!\w){re.escape(label)}", said))


def _place(label: str, quotes: list[str], said: str) -> tuple:
    """Exact names first, then the one that is mentioned first."""
    label = fold(label)
    at = said.find(label)
    return (label not in quotes, at < 0, at)
