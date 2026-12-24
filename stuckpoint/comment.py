"""After a session, the persona says why it struggled. This is opinion, not measurement."""
import json
from dataclasses import replace

from stuckpoint.measure import Finding, StepRecord
from stuckpoint.personas import Persona

MODEL_OPINION = "Modelin yorumu"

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
Look back at your steps and answer in Turkish, only with JSON:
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
    lines += [f"- {f.message}" for f in findings]
    return f"{persona.about}\n{INSTRUCTIONS}", "\n".join(lines)


def add_comment(reply: str, findings: list[Finding], step: StepRecord) -> list[Finding]:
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
    for i in reversed(range(len(findings))):
        if not findings[i].persona_mistake:
            comment = {"label": MODEL_OPINION, "why": why, "fix": fix}
            return findings[:i] + [replace(findings[i], comment=comment)] + findings[i + 1:]
    return findings + [Finding(
        "comment", MODEL_OPINION, why, "", step.url, step.number, step.screenshot, step.thought, fix
    )]
