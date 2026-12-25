"""Starts, stops and remembers runs. A run is both personas trying one task."""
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

from stuckpoint.browser import SIZES, BrowserDriver, open_browser
from stuckpoint.config import Settings
from stuckpoint.measure import SuccessSign
from stuckpoint.personas import USUAL, Persona
from stuckpoint.session import run_persona
from stuckpoint.store import PersonaStore

RUN_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")
PERSONA_ID = re.compile(r"[a-z]+|p-[0-9a-f]{8}")
MOST_PERSONAS = 6
PICTURE = re.compile(r"(step-\d{2,3}|final)\.png")
CUT_OFF = "Araç kapandığı için bu deneme yarıda kaldı."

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
        raise StartError("Site adresi geçerli değil. Örnek: http://localhost:3000")
    if not given.task.strip():
        raise StartError("Görev boş. Kişinin ne yapmasını istediğini yaz.")
    if not given.sign.strip():
        raise StartError("Başarı işareti boş. Görev bitince sayfada çıkan bir yazıyı ya da adresi yaz.")
    if given.size not in SIZES:
        raise StartError("Ekran boyutu laptop, tablet ya da telefon olabilir.")
    return replace(given, url=url, task=given.task.strip(), sign=given.sign.strip())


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
            raise StartError("En az bir kişi seç.")
        if len(set(ids)) != len(ids) or len(ids) > MOST_PERSONAS:
            raise StartError(f"Bir denemeye en çok {MOST_PERSONAS} farklı kişi katılabilir.")
        known = {p.id: p for p in self._store.all()}
        if any(i not in known for i in ids):
            raise StartError("Seçilen kişilerden biri silinmiş. Kişileri yeniden seç.")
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
        for persona_id in run["chosen"]:
            path = folder / persona_id / "log.json"
            if path.exists():
                run["personas"].append(json.loads(path.read_text(encoding="utf-8")))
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

    def picture(self, run_id: str, persona: str, name: str) -> Path | None:
        if not (RUN_ID.fullmatch(run_id) and PERSONA_ID.fullmatch(persona) and PICTURE.fullmatch(name)):
            return None
        path = self._folder / run_id / persona / name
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
            log.exception("run %s failed", self.id)
            if self.checked.is_set():
                self._save("failed", "Deneme yarıda kaldı: tarayıcı ya da site cevap vermedi.")
            elif "Executable doesn't exist" in str(e):
                self.start_error = "Tarayıcı kurulu değil. Terminalde çalıştır: uv run playwright install chromium"
            else:
                self.start_error = "Deneme başlatılamadı. Ayrıntı terminalde yazıyor."
        finally:
            self.client.close()
            self.checked.set()

    def _check_site(self, browser):
        try:
            driver = BrowserDriver(browser, self.input.url, {}, SIZES[self.input.size])
        except Error as e:
            log.info("could not open %s: %s", self.input.url, e)
            raise StartError(
                f"Site açılmadı: {self.input.url}. Adresi ve sitenin çalıştığını kontrol et."
            ) from e
        try:
            if driver.first_status >= 400:
                raise StartError(f"Site hata verdi ({driver.first_status}). Adresi kontrol et.")
            if SuccessSign(self.input.sign).present(driver.page.url, driver.visible_text()):
                raise StartError(
                    "Başarı işareti görev başlamadan önce de sayfada zaten var. "
                    "Yalnızca görev bitince çıkan bir işaret yaz."
                )
        finally:
            driver.close()

    def _try_personas(self, browser):
        for persona in self.personas:
            result = run_persona(
                browser, self.client, persona, self.input.url, self.input.task,
                SuccessSign(self.input.sign), self.folder / persona.id, self.stop.is_set,
                SIZES[persona.size or self.input.size],
            )
            if self.stop.is_set():
                return self._save("stopped")
            if result.outcome == "model_stop":
                said = json.loads((self.folder / persona.id / "log.json").read_text(encoding="utf-8"))["model_message"]
                full = "Yarım kaldı: model sınırı doldu. " if "sınırı" in said else "Yarım kaldı. "
                return self._save("failed", full + said)
            if result.outcome == "model_error":
                return self._save("failed", f"Model üst üste cevap vermedi: {result.steps[-1].error}")
        self._save("done")

    def _save(self, status: str, error: str = ""):
        self.folder.mkdir(parents=True, exist_ok=True)
        data = {"id": self.id, "created": self.created, "status": status, "error": error, **asdict(self.input),
                "names": [p.name for p in self.personas]}
        draft = self.folder / "run.json.new"
        draft.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        if status != "running":
            self.ended.set()
        os.replace(draft, self.folder / "run.json")
