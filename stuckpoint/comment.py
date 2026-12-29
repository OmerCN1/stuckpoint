"""After a session, the persona says why it struggled. This is opinion, not measurement."""
import json
import re
from dataclasses import replace

from stuckpoint.measure import PAGE_CHECKS, TEXTS_SHOWN, Finding, StepRecord
from stuckpoint.personas import Persona
from stuckpoint.text import fold

MODEL_OPINION = "Model’s comment"
TEXT = re.compile(r"\b(text|writing|words?|letters?|print|fonts?|labels?|characters?)\b")
HARD = re.compile(
    r"\b(small|tiny|pale|faint|faded|contrast|blurry|blurred|light gr[ae]y|illegible|unreadable)\b"
    r"|\b(hard|harder|difficult|difficulty|trouble|struggled?|unable|could ?n[o’']t|can ?n?[o’']t)\b.{0,25}\b(read|see)(ing)?\b"
)
READABLE = "The tool checked: all text it could measure is at least 12 px and has enough contrast."
DOUBTFUL = "The tool found no small or pale text, but it could not judge all of it: "
# Signs that a comment is about more than size and contrast. When in doubt it stays a finding.
MORE = re.compile(
    r"\b(find|finding|found|locate|where|how to|what to|whether|which one|know|click\w*|press\w*|tap|tapp\w+"
    r"|respon\w+|react\w*|happen\w*|work|works|worked|working|nothing|never|chang\w+|stuck|again|repeat\w*"
    r"|wrong|incorrect|invalid|errors?|warnings?|reject\w*|accept\w*|expect\w*|formats?|full|unavailable|missing"
    r"|confus\w+|unclear|understand\w*|vague|ambiguous|mean|means|meaning|steps?|long|slow\w*|took|wast\w+|wait\w*"
    r"|scroll\w*|hidden|hides?|behind|covered|covers|overlap\w*|cut off|disappear\w*|moving|moves|animat\w+"
    # Hard to read for a reason that is not measured.
    r"|images?|pictures?|photos?|icons?|logos?|videos?|maps?|charts?"
    r"|crowded|cramped|clutter\w*|dense|spacing|close together|italics?|cursive|thin|fancy|capitals?)\b"
)

COMMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "struggled": {"type": "boolean"},
        "why": {"type": "string"},
        "fix": {"type": "string"},
    },
    "required": ["struggled", "why", "fix"],
    "additionalProperties": False,
}

INSTRUCTIONS = """You have just tried a website. The picture shows the last page you saw.
Look back at your steps and answer in English, only with JSON:
- struggled: whether something on the site made the task hard for you
- why: what it was and where, in one or two sentences
- fix: one change to the site that would have helped, in one sentence
The tool's facts are correct even where you remember it differently."""


def build_comment_prompt(
    persona: Persona, task: str, steps: list[StepRecord], outcome: str, findings: list[Finding]
) -> tuple[str, str]:
    lines = [f"Task: {task[:600]}", "Your steps:"]
    lines += [f"{s.number}. {s.kind}: {s.thought[:120]}" for s in steps[-10:]]
    done = "completed" if outcome == "completed" else "not completed"
    lines.append(f"Facts measured by the tool: the task was {done}.")
    # What the tool found by looking at the page itself is kept back, so the opinion stays the model's own.
    # So is giving up: the persona knows that it did, and the names of untried controls would be a hint.
    lines += [f"- {f.message}" for f in findings if f.kind not in {*PAGE_CHECKS, "gave_up"}]
    return f"{persona.about}\n{INSTRUCTIONS}", "\n".join(lines)


def add_comment(
    reply: str, findings: list[Finding], steps: list[StepRecord], final_text: dict | None = None
) -> list[Finding]:
    """Put the comment inside the last problem measured on the site, or alone if there is none.

    No complaint, or an answer that cannot be read, changes nothing. A comment that only calls text
    small or pale is set aside when the tool measured every page and found none.
    """
    try:
        data = json.loads(reply)
        struggled, why, fix = data["struggled"], data["why"], data["fix"]
    except (ValueError, KeyError, TypeError):
        return findings
    if struggled is not True or not isinstance(why, str) or not isinstance(fix, str) or not why.strip():
        return findings
    why, fix = why.strip(), fix.strip()
    about_text = bool(TEXT.search(fold(why)) and HARD.search(fold(why)))
    looks = [(s.hard_to_read, s.doubtful_text) for s in steps]
    looks.append((final_text["hard"], final_text["doubtful"]) if final_text else (None, None))
    note, step = "", steps[-1]
    if about_text and all(hard == [] and doubtful is not None for hard, doubtful in looks):
        doubtful = list(dict.fromkeys(t for _, texts in looks for t in texts))
        note = DOUBTFUL + ", ".join(f"“{t}”" for t in doubtful[:TEXTS_SHOWN]) + "." if doubtful else READABLE
        if not doubtful and _only_about_text(why):
            return findings + [Finding(
                "comment", MODEL_OPINION, why, "", step.url, step.number, step.screenshot, step.thought, fix,
                note=note, set_aside=True,
            )]
    for i in reversed(range(len(findings))):
        if about_text and findings[i].kind == "hard_to_read" or not (
            findings[i].persona_mistake or findings[i].kind in PAGE_CHECKS
        ):
            comment = {"label": MODEL_OPINION, "why": why, "fix": fix, **({"note": note} if note else {})}
            return findings[:i] + [replace(findings[i], comment=comment)] + findings[i + 1:]
    return findings + [Finding(
        "comment", MODEL_OPINION, why, "", step.url, step.number, step.screenshot, step.thought, fix, note=note
    )]


def _only_about_text(why: str) -> bool:
    sentences = [s for s in re.split(r"[.!?;]+\s+|[.!?;]+$", fold(why)) if s.strip()]
    return all(HARD.search(s) and not MORE.search(s) for s in sentences)
