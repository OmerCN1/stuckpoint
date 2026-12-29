"""After a session, the persona says why it struggled. This is opinion, not measurement."""
import json
import re
from dataclasses import replace

from stuckpoint.measure import PAGE_CHECKS, Finding, StepRecord
from stuckpoint.personas import Persona
from stuckpoint.text import fold

MODEL_OPINION = "Model’s comment"
TEXT = re.compile(r"\b(text|writing|words?|letters?|print|fonts?|labels?|characters?)\b")
HARD = re.compile(
    r"\b(small|tiny|pale|faint|faded|contrast|blurry|blurred|light gr[ae]y|illegible|unreadable)\b"
    r"|\b(hard|harder|difficult|difficulty|trouble|struggled?|unable|could ?n[o’']t|can ?n?[o’']t)\b.{0,25}\b(read|see)(ing)?\b"
)
READABLE = "The tool checked: all text it could measure is at least 12 px and has enough contrast."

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


def add_comment(reply: str, findings: list[Finding], steps: list[StepRecord]) -> list[Finding]:
    """Put the comment inside the last problem measured on the site, or alone if there is none.

    No complaint, or an answer that cannot be read, changes nothing.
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
    note = READABLE if about_text and all(s.hard_to_read == [] for s in steps) else ""
    step = steps[-1]
    for i in reversed(range(len(findings))):
        if about_text and findings[i].kind == "hard_to_read" or not (
            findings[i].persona_mistake or findings[i].kind in PAGE_CHECKS
        ):
            comment = {"label": MODEL_OPINION, "why": why, "fix": fix, **({"note": note} if note else {})}
            return findings[:i] + [replace(findings[i], comment=comment)] + findings[i + 1:]
    return findings + [Finding(
        "comment", MODEL_OPINION, why, "", step.url, step.number, step.screenshot, step.thought, fix, note=note
    )]
