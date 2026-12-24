"""One persona trying one task: look, ask, act, measure."""
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from stuckpoint.actions import POINT_ACTIONS, InvalidReply, parse_reply
from stuckpoint.browser import BrowserDriver
from stuckpoint.measure import Finding, StepRecord, SuccessSign, find_problems

# Given the current screenshot and the steps so far, return the model's raw reply.
Ask = Callable[[bytes, list[StepRecord]], str]


class SignAlreadyPresent(ValueError):
    """The success sign is on the page before the task starts, so it proves nothing."""


@dataclass(frozen=True)
class SessionResult:
    outcome: str  # completed, claimed_done, gave_up or step_limit
    steps: list[StepRecord]
    findings: list[Finding]


def run_session(
    driver: BrowserDriver, ask: Ask, sign: SuccessSign, step_limit: int, run_dir: Path
) -> SessionResult:
    def sign_present():
        return sign.present(driver.page.url, driver.visible_text())

    if sign_present():
        raise SignAlreadyPresent(sign.value)
    run_dir.mkdir(parents=True, exist_ok=True)
    steps: list[StepRecord] = []
    outcome = "step_limit"
    while len(steps) < step_limit:
        number = len(steps) + 1
        shot = driver.screenshot()
        name = f"step-{number:02}.png"
        (run_dir / name).write_bytes(shot)
        url = driver.page.url
        reply = ask(shot, steps)
        try:
            action = parse_reply(reply)
        except InvalidReply as e:
            steps.append(StepRecord(number, "invalid", "", url, None, name, error=str(e)))
            continue
        ends = {"done": "claimed_done", "give_up": "gave_up"}.get(action.kind)
        result = None if ends else driver.perform(action)
        point = (action.x, action.y) if action.kind in POINT_ACTIONS else (None, None)
        steps.append(StepRecord(
            number, action.kind, action.thought, url, result, name, action.text, *point
        ))
        if sign_present():
            outcome = "completed"
            break
        if ends:
            outcome = ends
            break
    (run_dir / "final.png").write_bytes(driver.screenshot())
    findings = find_problems(steps, outcome)
    session = SessionResult(outcome, steps, findings)
    log = json.dumps({"sign": sign.value, "step_limit": step_limit, **asdict(session)},
                     ensure_ascii=False, indent=2)
    (run_dir / "log.json").write_text(log, encoding="utf-8")
    return session
