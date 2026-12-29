"""Runs the 132 counted sessions one after another. Start it again to carry on where it stopped.

uv run python -m benchmark.run
"""
import hashlib
import json
import shutil
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from benchmark.sites import ALL, SITES, VERSIONS, SiteServer
from stuckpoint.config import BASE_URLS, Settings
from stuckpoint.measure import SuccessSign
from stuckpoint.model import ModelClient
from stuckpoint.personas import MERT, NERMIN
from stuckpoint.session import run_persona

ROOT = Path(__file__).parent.parent
MODEL = "qwen3-vl:8b-instruct"
REPEATS = 3
DONE = "finished.json"


def jobs(repeats=REPEATS):
    """One full round of everything before the next, so that a slow hour does not hit one site only."""
    return [
        (site, version, persona, n)
        for n in range(1, repeats + 1) for site in ALL for version in VERSIONS for persona in (NERMIN, MERT)
    ]


def fingerprint() -> str:
    """Changes when the tool or the sites change. Results from different code must not be mixed."""
    files = sorted(p for p in [*(ROOT / "stuckpoint").glob("*.py"), *SITES.rglob("*")] if p.is_file())
    digest = hashlib.sha256()
    for file in files:
        digest.update(str(file.relative_to(ROOT)).encode() + file.read_bytes())
    return digest.hexdigest()[:16]


def run_all(folder: Path, client, todo=None):
    folder.mkdir(parents=True, exist_ok=True)
    note = folder / "code.txt"
    if note.exists() and note.read_text() != fingerprint():
        raise SystemExit("The tool or the sites changed since this round began. Start a new round.")
    note.write_text(fingerprint())
    todo = todo or jobs()
    with sync_playwright() as playwright, SiteServer() as server:
        browser = playwright.chromium.launch()
        for i, (site, version, persona, n) in enumerate(todo, 1):
            name = f"{site.name}-{version}-{persona.name.lower()}-{n}"
            run = folder / name
            if (run / DONE).exists():
                continue
            shutil.rmtree(run, ignore_errors=True)  # half of a run that was cut off
            start = time.monotonic()
            result = run_persona(
                browser, client, persona, server.url(site, version), site.task, SuccessSign(site.sign), run
            )
            seconds = round(time.monotonic() - start)
            if result.outcome == "model_stop":  # not a result; this run is done again next time
                raise SystemExit(f"{name}: {json.loads((run / 'log.json').read_text())['model_message']}")
            if result.outcome == "model_error":
                with (folder / "model-errors.txt").open("a") as f:
                    f.write(f"{name}: {result.steps[-1].error}\n")
                raise SystemExit(f"{name}: the model does not answer. Start again to carry on.")
            (run / DONE).write_text(json.dumps({"seconds": seconds}))
            print(f"{i}/{len(todo)} {name} {result.outcome} {len(result.steps)} steps {seconds}s", flush=True)
        browser.close()


if __name__ == "__main__":
    run_all(ROOT / "runs-benchmark" / "round-3", ModelClient(Settings("ollama", MODEL, BASE_URLS["ollama"])))
    print("ALL DONE")
