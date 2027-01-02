"""Starts, stops and remembers runs. A run is the chosen personas trying one task, once or several times each."""
import json
import logging
import os
import re
import secrets
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, sync_playwright

from stuckpoint.browser import SIZES, BrowserDriver, browser_missing, open_browser
from stuckpoint.compare import comparable, compare_runs, same_input
from stuckpoint.config import (
    BASE_URLS, GEMINI, GEMINI_KEY_FILE, SETTINGS_FILE, ConfigError, Settings, load_settings, read_gemini_key,
)
from stuckpoint.connections import CONNECTIONS_NAME, Connections
from stuckpoint.folder import shown
from stuckpoint.measure import SuccessSign
from stuckpoint.model import list_models
from stuckpoint.personas import USUAL, Persona
from stuckpoint.repeats import repeated
from stuckpoint.session import SignAlreadyPresent, run_persona
from stuckpoint.store import PersonaStore
from stuckpoint.untried import untried

RUN_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")
PERSONA_ID = re.compile(r"[a-z]+|p-[0-9a-f]{8}")
FOLDER = re.compile(rf"({PERSONA_ID.pattern})(\.[2-9])?")  # of one try; the first has no number
MOST_PERSONAS = 6
MOST_TRIES = 5
PICTURE = re.compile(r"(step-\d{2,3}|final)\.png")
CUT_OFF = "This run was cut off because Stuckpoint was closed, or it is still going in a terminal."

log = logging.getLogger("stuckpoint")


class StartError(Exception):
    """The run cannot start. The text is for the user."""


class Busy(Exception):
    pass


@dataclass(frozen=True)
class RunInput:
    url: str
    task: str
    sign: str
    provider: str
    model: str
    size: str = "laptop"
    personas: tuple[str, ...] = USUAL
    tries: int = 1  # of each persona


def clean_input(given: RunInput) -> RunInput:
    url = given.url.strip()
    if url and "://" not in url:
        host = urlsplit("//" + url).hostname or ""
        local = host == "localhost" or re.fullmatch(r"[\d.]+", host) or host.endswith(".local")
        url = ("http://" if local else "https://") + url
    try:
        parts = urlsplit(url)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname) and " " not in url
    except ValueError:
        valid = False
    if not valid:
        raise StartError("The site address is not valid. Example: http://localhost:3000")
    if not given.task.strip():
        raise StartError("The task is empty. Say what the persona should do.")
    if not given.sign.strip():
        raise StartError("The success sign is empty. Enter a text or an address that appears when the task is done.")
    if given.size not in SIZES:
        raise StartError("The screen can be laptop, tablet or phone.")
    if not 1 <= given.tries <= MOST_TRIES:
        raise StartError(f"Each persona can have 1 to {MOST_TRIES} tries.")
    return replace(given, url=url, task=given.task.strip(), sign=given.sign.strip())


def ollama_url(own: Settings) -> str:
    return own.base_url if own.provider == "ollama" else BASE_URLS["ollama"]


def choose_model(
    provider: str, model: str, settings_file: Path = SETTINGS_FILE,
    key_file: Path = GEMINI_KEY_FILE, find_models=list_models,
) -> Settings:
    """The settings for this model, once it is known that it can be used."""
    own = load_settings(settings_file, key_file)
    if (provider, model) == (own.provider, own.model):
        chosen = own
    elif provider == "ollama":
        chosen = Settings("ollama", model, ollama_url(own))
    elif provider == "gemini" and model in GEMINI:
        chosen = Settings("gemini", model, BASE_URLS["gemini"], read_gemini_key(key_file))
    else:
        chosen = connections_of(settings_file, key_file).find(provider, model)
        if not chosen:
            raise StartError(
                "This model is not set up. Add it on the start page under “Use another model”, "
                f"or in the settings file ({shown(settings_file)})."
            )
    if chosen.provider == "ollama":
        found = find_models(chosen.base_url)
        if found is None:
            raise StartError("Ollama is not running. Open the Ollama app and try again, or choose another model.")
        if chosen.model not in found:
            raise StartError(f"The model is not on your computer. Run this in the terminal: ollama pull {chosen.model}")
    return chosen


def connections_of(settings_file: Path, key_file: Path) -> Connections:
    """What was added on the screen is kept next to the settings file."""
    return Connections(settings_file.with_name(CONNECTIONS_NAME), key_file)


def config_problem(e: ConfigError, settings_file: Path, key_file: Path) -> str:
    names_its_file = any(words in str(e) for words in ("Gemini key", key_file.name, CONNECTIONS_NAME))
    return str(e) if names_its_file else f"The settings file could not be read ({shown(settings_file)}): {e}"


def _folder_name(persona_id: str, number: int) -> str:
    return persona_id if number == 1 else f"{persona_id}.{number}"


class RunManager:
    """Runs one at a time, because one local model is all the computer can carry."""

    def __init__(self, folder: Path, make_client: Callable[[Settings], object], store: PersonaStore):
        self._folder = folder
        self._store = store
        self._make_client = make_client
        self._lock = threading.Lock()
        self._active: _ActiveRun | None = None

    def _chosen(self, ids: tuple[str, ...]) -> list[Persona]:
        if not ids:
            raise StartError("Choose at least one persona.")
        if len(set(ids)) != len(ids) or len(ids) > MOST_PERSONAS:
            raise StartError(f"At most {MOST_PERSONAS} different personas can take part in a run.")
        known = {p.id: p for p in self._store.all()}
        if any(i not in known for i in ids):
            raise StartError("One of the chosen personas has been deleted. Choose again.")
        return [known[i] for i in ids]

    def start(self, given: RunInput, settings: Settings) -> str:
        personas = self._chosen(given.personas)
        with self._lock:
            if self._active and self._active.ended.is_set():
                self._active.thread.join(15)  # only its browser is still closing
            if self._active and self._active.thread.is_alive():
                raise Busy
            run_id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
            run = self._active = _ActiveRun(
                run_id, given, self._folder / run_id, self._make_client(settings), personas
            )
            run.thread.start()
        run.checked.wait()
        if run.start_error:
            run.thread.join()
            raise StartError(run.start_error)
        return run_id

    def stop(self, run_id: str) -> bool:
        run = self._active
        if not run or run.id != run_id or not run.thread.is_alive():
            return False
        run.stop.set()
        return True

    def wait(self, run_id: str, seconds: float) -> bool:
        """Whether the run is over and its browser closed, after waiting this long at most."""
        run = self._active
        if run and run.id == run_id:
            run.thread.join(seconds)
            return not run.thread.is_alive()
        return True

    def get(self, run_id: str) -> dict | None:
        """The run with everything its personas have done so far."""
        if not RUN_ID.fullmatch(run_id):
            return None
        folder = self._folder / run_id
        try:
            run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        active = self._active
        if run["status"] == "running" and not (active and active.id == run_id and active.thread.is_alive()):
            # It may have ended between the two looks.
            run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
            if run["status"] == "running":
                run |= {"status": "failed", "error": CUT_OFF}
        run["chosen"] = [i for i in run.get("personas", USUAL) if PERSONA_ID.fullmatch(i)]
        run.setdefault("names", ["Nermin", "Mert"])  # runs from before personas could be chosen
        run["personas"] = []
        run.setdefault("tries", 1)
        for number in range(1, run["tries"] + 1):
            for name in (_folder_name(i, number) for i in run["chosen"]):
                path = folder / name / "log.json"
                if path.exists():
                    log = json.loads(path.read_text(encoding="utf-8"))
                    run["personas"].append({**log, "try": number, "folder": name})
        over = run["status"] != "running" and run["tries"] > 1
        run["repeated"] = repeated(run["personas"]) if over else None
        # Before the end, most of it would only be what nobody has come to yet.
        run["untried"] = untried(run["personas"]) if run["status"] == "done" else None
        return run

    def list(self) -> list[dict]:
        if not self._folder.exists():
            return []
        runs = [self.get(p.name) for p in sorted(self._folder.iterdir(), reverse=True)]
        keep = ("id", "url", "task", "status", "created", "model")
        return [
            {k: run[k] for k in keep}
            | {"outcomes": [{"persona": p["persona"], "outcome": p["outcome"]} for p in run["personas"]]}
            for run in runs if run
        ]

    def comparison(self, run_id: str, before_id: str | None = None) -> dict | None:
        """This run against an earlier one with the same input, the latest unless another is asked for.

        `choices` is empty if there is none. None means that a run was not found.
        """
        run = self.get(run_id)
        if not run:
            return None
        earlier = []
        if run["status"] == "done":
            names = sorted((p.name for p in self._folder.iterdir() if p.name < run_id), reverse=True)
            earlier = [
                r for r in map(self.get, names)
                if r and r["status"] == "done" and same_input(r, run) and comparable(r, run)
            ]
        choices = [{"id": r["id"], "created": r["created"]} for r in earlier]
        if before_id is None and not earlier:
            return {"choices": []}
        before = next((r for r in earlier if before_id in (None, r["id"])), None)
        return before and {"choices": choices, "before": before["id"], **compare_runs(before, run)}

    def picture(self, run_id: str, folder: str, name: str) -> Path | None:
        if not (RUN_ID.fullmatch(run_id) and FOLDER.fullmatch(folder) and PICTURE.fullmatch(name)):
            return None
        path = self._folder / run_id / folder / name
        return path if path.is_file() else None


class _ActiveRun:
    def __init__(self, run_id: str, given: RunInput, folder: Path, client, personas: list[Persona]):
        self.personas = personas
        self.id, self.input, self.folder, self.client = run_id, given, folder, client
        self.stop, self.checked, self.ended = (threading.Event() for _ in range(3))
        self.start_error = ""
        self.created = datetime.now().isoformat(timespec="seconds")
        self.thread = threading.Thread(target=self._work, daemon=True)

    def _work(self):
        try:
            with sync_playwright() as playwright:
                browser = open_browser(playwright)
                self._check_site(browser)
                self._save("running")
                self.checked.set()
                self._try_personas(browser)
        except StartError as e:
            self.start_error = str(e)
        except Exception as e:
            # Ctrl+C in a terminal also ends the browser, perhaps a moment before the stop is known here.
            if self.checked.is_set() and self.stop.wait(1):
                return self._save("stopped")
            log.exception("run %s failed", self.id)
            if self.checked.is_set():
                self._save("failed", "The run was cut off: the browser or the site did not respond.")
            elif browser_missing(e):
                self.start_error = "The browser is not installed. Close Stuckpoint and start it again to download it."
            else:
                self.start_error = "The run could not start. The terminal shows the details."
        finally:
            self.client.close()
            self.checked.set()

    def _check_site(self, browser):
        try:
            driver = BrowserDriver(browser, self.input.url, {}, SIZES[self.input.size])
        except Error as e:
            log.info("could not open %s: %s", self.input.url, e)
            raise StartError(
                f"The site did not open: {self.input.url}. Check the address and that the site is running."
            ) from e
        try:
            if driver.first_status >= 400:
                raise StartError(f"The site answered with an error ({driver.first_status}). Check the address.")
            if SuccessSign(self.input.sign).present(driver.page.url, driver.visible_text()):
                raise StartError(
                    "The success sign is already on the page before the task begins. "
                    "Enter a sign that appears only when the task is done."
                )
        finally:
            driver.close()

    def _try_personas(self, browser):
        # Everyone has a turn before the next round, so a run that ends early still says something about each.
        for number in range(1, self.input.tries + 1):
            for persona in self.personas:
                if not self._try(browser, persona, number):
                    return
        self._save("done")

    def _try(self, browser, persona: Persona, number: int) -> bool:
        """One try. False if the run is over with it."""
        folder = self.folder / _folder_name(persona.id, number)
        try:
            result = run_persona(
                browser, self.client, persona, self.input.url, self.input.task,
                SuccessSign(self.input.sign), folder, self.stop.is_set,
                SIZES[persona.size or self.input.size],
            )
        except SignAlreadyPresent:
            which = f"{persona.name}’s try {number}" if self.input.tries > 1 else f"{persona.name}’s turn"
            self._save("failed", f"Unfinished: the success sign was already on the page when {which} began. "
                       "The site probably keeps what was done in an earlier turn. Reset it before you run this again.")
            return False
        if self.stop.is_set():
            self._save("stopped")
        elif result.outcome == "model_stop":
            said = json.loads((folder / "log.json").read_text(encoding="utf-8"))["model_message"]
            full = "Unfinished: the model’s limit is used up. " if "limit" in said else "Unfinished. "
            self._save("failed", full + said)
        elif result.outcome == "model_error":
            self._save("failed", f"The model failed to answer several times in a row: {result.steps[-1].error}")
        else:
            return True
        return False

    def _save(self, status: str, error: str = ""):
        self.folder.mkdir(parents=True, exist_ok=True)
        data = {"id": self.id, "created": self.created, "status": status, "error": error, **asdict(self.input),
                "names": [p.name for p in self.personas]}
        draft = self.folder / "run.json.new"
        draft.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        if status != "running":
            self.ended.set()
        os.replace(draft, self.folder / "run.json")
