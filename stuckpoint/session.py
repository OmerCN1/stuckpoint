"""One persona trying one task: look, ask, act, measure."""
import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from playwright.sync_api import Browser

from stuckpoint.actions import POINT_ACTIONS, InvalidReply, parse_reply
from stuckpoint.browser import BrowserDriver
from stuckpoint.measure import Finding, StepRecord, SuccessSign, find_problems
from stuckpoint.model import ModelClient, ModelError
from stuckpoint.personas import Persona, build_prompt

MODEL_FAILURES = 3  # in a row, before the session is abandoned

# Given the current screenshot and the steps so far, return the model's raw reply.
Ask = Callable[[bytes, list[StepRecord]], str]


class SignAlreadyPresent(ValueError):
    """The success sign is on the page before the task starts, so it proves nothing."""


@dataclass(frozen=True)
class SessionResult:
    outcome: str  # completed, claimed_done, gave_up, step_limit or model_error
    steps: list[StepRecord]
    findings: list[Finding]


def run_session(
    driver: BrowserDriver, ask: Ask, sign: SuccessSign, step_limit: int, run_dir: Path,
    about: dict | None = None,
) -> SessionResult:
    def sign_present():
        return sign.present(driver.page.url, driver.visible_text())

    if sign_present():
        raise SignAlreadyPresent(sign.value)
    run_dir.mkdir(parents=True, exist_ok=True)
    steps: list[StepRecord] = []
    outcome, failures = "step_limit", 0
    while len(steps) < step_limit:
        number = len(steps) + 1
        shot = driver.screenshot()
        name = f"step-{number:02}.png"
        (run_dir / name).write_bytes(shot)
        url = driver.page.url
        start = time.monotonic()
        try:
            action = parse_reply(ask(shot, steps))
        except (InvalidReply, ModelError) as e:
            seconds = round(time.monotonic() - start, 1)
            steps.append(StepRecord(number, "invalid", "", url, None, name, error=str(e), seconds=seconds))
            failures = failures + 1 if isinstance(e, ModelError) else 0
            if failures == MODEL_FAILURES:
                outcome = "model_error"
                break
            continue
        seconds, failures = round(time.monotonic() - start, 1), 0
        ends = {"done": "claimed_done", "give_up": "gave_up"}.get(action.kind)
        result = None if ends else driver.perform(action)
        point = (action.x, action.y) if action.kind in POINT_ACTIONS else (None, None)
        steps.append(StepRecord(
            number, action.kind, action.thought, url, result, name, action.text, *point,
            seconds=seconds,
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
    log = json.dumps({**(about or {}), "sign": sign.value, "step_limit": step_limit, **asdict(session)},
                     ensure_ascii=False, indent=2)
    (run_dir / "log.json").write_text(log, encoding="utf-8")
    return session


def run_persona(
    browser: Browser, client: ModelClient, persona: Persona, url: str, task: str,
    sign: SuccessSign, run_dir: Path,
) -> SessionResult:
    """Let one persona try the task, seeing and typing only what the persona may."""

    def ask(screenshot, steps):
        return client.ask(*build_prompt(persona, task, steps), persona.view(screenshot))

    driver = BrowserDriver(browser, url, persona.identity)
    try:
        about = {"persona": persona.name, "blur": persona.blur, "url": url, "task": task}
        return run_session(driver, ask, sign, persona.step_limit, run_dir, about)
    finally:
        driver.close()
