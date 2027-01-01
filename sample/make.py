"""Makes docs/sample-report/index.html, the report that the README links to.

It replays the recorded answers in answers.json on the practice site, so it needs no model:
    uv run python -m sample.make
"""
import json
import tempfile
import time
from pathlib import Path

from benchmark.sites import ALL, SiteServer
from stuckpoint.config import GEMINI, Settings
from stuckpoint.export import report_file
from stuckpoint.runs import RunInput, RunManager
from stuckpoint.store import PersonaStore

ANSWERS = Path(__file__).parent / "answers.json"
PAGE = Path(__file__).parents[1] / "docs" / "sample-report" / "index.html"
REPOSITORY = "https://github.com/OmerCN1/stuckpoint"

HEAD = """<meta name="description" content="Two AI personas try to book a table on a practice website and get stuck. Step through what they saw and what the tool measured.">
<meta property="og:title" content="A sample Stuckpoint report">
<meta property="og:description" content="Two AI personas try to book a table on a practice website and get stuck. Step through what they saw and what the tool measured.">
<meta property="og:image" content="https://omercn1.github.io/stuckpoint/images/report.png">
"""
NOTE = f"""<div class="top"><p class="message note"><strong>This is a sample report.</strong>
<a href="{REPOSITORY}">Stuckpoint</a> lets AI personas try a task on a website and shows where they get stuck.
The restaurant is a practice site with a defect built in on purpose.
The answers of the model were recorded on 29 December 2026 and replayed to make this page.</p></div>
"""


class Replay:
    """Gives each persona its recorded answers, in order."""

    def __init__(self, recording: dict):
        self.convention = GEMINI[recording["model"]].convention
        self._answers = {who: iter(answers) for who, answers in recording["personas"].items()}

    def ask(self, system, user, picture, schema=None):
        who = next(who for who in self._answers if who.capitalize() in system)
        return next(self._answers[who])

    def close(self):
        pass


def replay(recording: dict, folder: Path) -> str:
    """Run the recording and return its report."""
    site = next(s for s in ALL if s.name == recording["site"])
    runs = RunManager(folder / "runs", lambda _: Replay(recording), PersonaStore(folder / "personas.json"))
    with SiteServer() as server:
        given = RunInput(server.url(site, "faulty"), site.task, site.sign, "gemini", recording["model"],
                         personas=tuple(recording["personas"]))
        run_id = runs.start(given, Settings("gemini", recording["model"], ""))
        while (run := runs.get(run_id))["status"] == "running":
            time.sleep(0.2)
    if run["status"] != "done":
        raise SystemExit(f"The replay did not finish: {run['error']}")
    return report_file(run, None, runs.picture)


def with_note(page: str) -> str:
    """Visitors come here without knowing Stuckpoint, so the page says what it is."""
    for before in ("<title>", '<main id="view"'):
        if page.count(before) != 1:
            raise SystemExit(f"The report no longer has one {before}")
    return page.replace("<title>", HEAD + "<title>").replace('<main id="view"', NOTE + '<main id="view"')


def main():
    with tempfile.TemporaryDirectory() as folder:
        page = replay(json.loads(ANSWERS.read_text(encoding="utf-8")), Path(folder))
    PAGE.parent.mkdir(parents=True, exist_ok=True)
    PAGE.write_text(with_note(page), encoding="utf-8")
    print(PAGE, len(page) // 1024, "KB")


if __name__ == "__main__":
    main()
