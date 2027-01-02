"""One persona trying one task: look, ask, act, measure."""
import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from playwright.sync_api import Browser

from stuckpoint.actions import POINT_ACTIONS, InvalidReply, parse_reply
from stuckpoint.browser import SIZES, BrowserDriver, Size
from stuckpoint.coordinates import XY
from stuckpoint.comment import COMMENT_SCHEMA, add_comment, build_comment_prompt
from stuckpoint.measure import Finding, StepRecord, SuccessSign, find_problems
from stuckpoint.model import ModelClient, ModelError, ModelStop
from stuckpoint.personas import Persona, build_prompt

MODEL_FAILURES = 3  # in a row, before the session is abandoned
LOG = "log.json"
FINAL = "final.png"

# Given the current screenshot and the steps so far, return the model's raw reply.
Ask = Callable[[bytes, list[StepRecord]], str]


class Stopped(Exception):
    """The user ended the run."""


class SignAlreadyPresent(ValueError):
    """The success sign is on the page before the task starts, so it proves nothing."""


@dataclass(frozen=True)
class SessionResult:
    outcome: str  # completed, claimed_done, gave_up, step_limit, model_error, model_stop or stopped
    steps: list[StepRecord]
    findings: list[Finding]
    final_text: dict | None = None  # check_text of the last page, which no step was taken on


def run_session(
    driver: BrowserDriver, ask: Ask, sign: SuccessSign, step_limit: int, run_dir: Path,
    about: dict | None = None,
) -> SessionResult:
    """Run one session. log.json is rewritten at every step, so it can be followed live."""

    def sign_present():
        return sign.present(driver.page.url, driver.visible_text())

    def save(outcome, findings=(), current=None, **more):
        _write_log(run_dir, {
            **(about or {}), "sign": sign.value, "step_limit": step_limit, "outcome": outcome,
            "current": current, "steps": [asdict(s) for s in steps],
            "findings": [asdict(f) for f in findings], **more,
        })

    if sign_present():
        raise SignAlreadyPresent(sign.value)
    run_dir.mkdir(parents=True, exist_ok=True)
    steps: list[StepRecord] = []
    readable: dict[str, dict] = {}  # per page, the texts that were easy to read and where they were seen
    outcome, failures, more = "step_limit", 0, {}
    while len(steps) < step_limit:
        number = len(steps) + 1
        shot = driver.screenshot()
        name = f"step-{number:02}.png"
        (run_dir / name).write_bytes(shot)
        seen = driver.check_text() or {}
        text = {"hard_to_read": seen.get("hard"), "doubtful_text": seen.get("doubtful")}
        save(None, current={"number": number, "screenshot": name})
        url = driver.page.url
        for t in seen.get("fine", ()):
            readable.setdefault(url, {}).setdefault(t["text"], [number, t["x"], t["y"]])
        start = time.monotonic()
        try:
            action = parse_reply(ask(shot, steps))
        except Stopped:
            outcome = "stopped"
            break
        except ModelStop as e:
            outcome, more = "model_stop", {"model_message": str(e)}
            break
        except (InvalidReply, ModelError) as e:
            seconds = round(time.monotonic() - start, 1)
            steps.append(StepRecord(number, "invalid", "", url, None, name, error=str(e), seconds=seconds, **text))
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
            seconds=seconds, **text, controls=driver.controls() if ends == "gave_up" else None,
        ))
        left_for = result.blocked_url if result else None
        if sign_present() or (left_for and sign.is_url and sign.present(left_for, "")):
            outcome = "completed"
            break
        if ends:
            outcome = ends
            break
    (run_dir / FINAL).write_bytes(driver.screenshot())
    final_text = driver.check_text()
    if final_text:
        final_text = {k: v for k, v in final_text.items() if k != "fine"}
    findings = find_problems(steps, outcome)
    save(outcome, findings, final_text=final_text, readable=readable, controls=driver.coverage.saved(), **more)
    return SessionResult(outcome, steps, findings, final_text)


def run_persona(
    browser: Browser, client: ModelClient, persona: Persona, url: str, task: str,
    sign: SuccessSign, run_dir: Path, should_stop: Callable[[], bool] = lambda: False,
    size: Size = SIZES["laptop"],
) -> SessionResult:
    """Let one persona try the task, seeing and typing only what the persona may."""

    convention = getattr(client, "convention", XY).at(size.width, size.height)

    def ask(screenshot, steps):
        prompt = build_prompt(persona, task, steps, convention)
        picture = persona.view(screenshot)
        return convention.to_xy(
            _unless_stopped(lambda: client.ask(*prompt, picture, convention.schema), should_stop)
        )

    driver = BrowserDriver(browser, url, persona.identity, size, persona.mouse)
    try:
        about = {"persona": persona.name, "persona_id": persona.id, "description": persona.description,
                 "blur": persona.blur, "mouse": persona.mouse, "url": url, "task": task,
                 "viewport": [size.width, size.height]}
        session = run_session(driver, ask, sign, persona.step_limit, run_dir, about)
    finally:
        driver.close()
    if session.outcome in ("stopped", "model_error", "model_stop") or not session.steps:
        return session
    prompt = build_comment_prompt(persona, task, session.steps, session.outcome, session.findings)
    picture = persona.view((run_dir / FINAL).read_bytes())
    try:
        reply = _unless_stopped(lambda: client.ask(*prompt, picture, COMMENT_SCHEMA), should_stop)
    except (ModelError, Stopped):
        return session
    findings = add_comment(reply, session.findings, session.steps, session.final_text)
    log = json.loads((run_dir / LOG).read_text(encoding="utf-8"))
    _write_log(run_dir, {**log, "findings": [asdict(f) for f in findings]})
    return replace(session, findings=findings)


def _write_log(run_dir: Path, data: dict):
    """Replace the file in one move, so a reader never sees half of it."""
    draft = run_dir / (LOG + ".new")
    draft.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(draft, run_dir / LOG)


def _unless_stopped(call: Callable[[], str], should_stop: Callable[[], bool]) -> str:
    """Wait for a slow model call on the side, so that stopping takes effect at once."""
    box = {}

    def work():
        try:
            box["value"] = call()
        except BaseException as e:
            box["error"] = e

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    while thread.is_alive():
        if should_stop():
            raise Stopped
        thread.join(0.1)
    if "error" in box:
        raise box["error"]
    return box["value"]
