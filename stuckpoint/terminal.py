"""One run from the terminal: `stuckpoint run ADDRESS --task "..." --success "..."`.

Progress goes to stderr and the result to stdout, so that a script can read one without the other.
"""
import argparse
import json
import sys
from functools import partial
from pathlib import Path

from stuckpoint.browser import SIZES
from stuckpoint.compare import OUTCOMES, folder_of, id_of
from stuckpoint.config import (
    GEMINI, GEMINI_KEY_FILE, SETTINGS_FILE, ConfigError, Settings, load_settings,
)
from stuckpoint.export import report_file
from stuckpoint.folder import RUNS_FOLDER, shown
from stuckpoint.measure import DID, MEASURED
from stuckpoint.model import ModelClient, list_models
from stuckpoint.personas import USUAL
from stuckpoint.repeats import CUT_OFF
from stuckpoint.runs import (
    MOST_TRIES, RunInput, RunManager, StartError, choose_model, clean_input, config_problem, connections_of,
)
from stuckpoint.store import PERSONAS_FILE, PersonaError, PersonaStore
from stuckpoint.text import fold
from stuckpoint.usage import Usage

CLEAN, PROBLEMS, UNFINISHED, INTERRUPTED = 0, 1, 2, 130  # argparse also ends with 2
JSON_VERSION = 1  # goes up when a field is renamed, removed or changes its meaning
STDOUT = "-"
SAVED = ("id", "url", "task", "sign", "provider", "model", "size", "created")
FINDING = ("kind", "message", "fix", "place", "url", "step", "note")
ENDINGS = """exit codes:
  0    every persona had its turn and nothing was measured
  1    the tool measured at least one problem
  2    the run could not start or did not finish
  130  stopped with Ctrl+C

Only findings labelled "Measured" count. What the model says, unclear findings
and a persona's own mistakes are listed, but never change the exit code.
"""


def add_command(commands):
    p = commands.add_parser(
        "run", help="try a task once and print the findings, without opening the screen",
        description="Lets the personas try one task on your site and prints what was found.",
        epilog=ENDINGS, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("url", metavar="ADDRESS", help="where the personas start, for example http://localhost:3000")
    p.add_argument("--task", required=True, help="what the personas should do")
    p.add_argument("--success", required=True, metavar="SIGN",
                   help="text or an address that appears only when the task is done")
    p.add_argument("--persona", action="append", metavar="NAME",
                   help="who takes part; repeat it for more than one (usually Nermin and Mert)")
    p.add_argument("--size", choices=SIZES, default="laptop", help="the screen (usually laptop)")
    p.add_argument("--tries", type=int, choices=range(1, MOST_TRIES + 1), default=1,
                   help="how often each persona tries the task (usually 1); each try costs as much as the first")
    p.add_argument("--model", help=f"an Ollama model, one of {', '.join(GEMINI)}, or a model you added on the screen "
                                    f"(usually the one in {shown(SETTINGS_FILE)})")
    p.add_argument("--json", metavar="FILE", help=f'save the result as JSON; "{STDOUT}" prints it instead of the summary')
    p.add_argument("--report", metavar="FILE", help="save the whole report as one HTML file")


def run(
    args: argparse.Namespace, runs_folder: Path = RUNS_FOLDER, settings_file: Path = SETTINGS_FILE,
    make_client=None, find_models=list_models, personas_file: Path = PERSONAS_FILE,
    key_file: Path = GEMINI_KEY_FILE, usage: Usage | None = None,
) -> int:
    """Returns the exit code."""
    store = PersonaStore(personas_file)
    runs = RunManager(runs_folder, make_client or partial(ModelClient, usage=usage or Usage()), store)
    run_id = None
    try:
        try:
            _check_files(args)
            settings = _settings(args.model, settings_file, key_file, find_models)
            given = clean_input(RunInput(
                args.url, args.task, args.success, settings.provider, settings.model, args.size,
                _persona_ids(args.persona, store), args.tries,
            ))
            if settings.leaves_computer:
                _say(f"Screenshots of the site go to {settings.provider} ({settings.model}).")
            if settings.leaves_computer or given.tries > 1:
                # One more each for the comment at the end.
                most = given.tries * sum(p.step_limit + 1 for p in store.all() if p.id in given.personas)
                _say(f"Sends {most} requests to the model at most.")
            _say(f"Opening {given.url}")
            run_id = runs.start(given, settings)
        except (StartError, PersonaError) as e:
            return not_started(args, str(e))
        except ConfigError as e:
            return not_started(args, config_problem(e, settings_file, key_file))
        _follow(runs, run_id)
        code = None
    except KeyboardInterrupt:
        _say("Stopping.")
        if run_id:
            runs.stop(run_id)
            runs.wait(run_id, 15)
        code = INTERRUPTED
    found = runs.get(run_id) if run_id else None
    if not found:
        return not_started(args, "Stopped before the run began.", INTERRUPTED)
    result = summary(found, runs_folder, code)
    saved = _save(args, runs, found, result)
    if args.json == STDOUT:
        print(_as_json(result))
    else:
        print(_as_text(result))
    return result["exit_code"] if saved else UNFINISHED


def summary(found: dict, runs_folder: Path, code: int | None = None) -> dict:
    """What the JSON holds. `found` is a run as RunManager gives it."""
    findings, aside = [], []
    repeated = found.get("repeated")
    for p in found["personas"]:
        for f in p["findings"]:
            if f.get("set_aside"):
                aside.append(_finding(found, p, f, runs_folder))
            elif not repeated:
                findings.append(_finding(found, p, f, runs_folder))
    if repeated:  # the same problem is listed once for each persona
        by_try = {(id_of(p), p["try"]): p for p in found["personas"]}
        for e in repeated["findings"]:
            p = by_try[e["persona_id"], e["try"]]
            counted = {} if e["opinion"] else {"seen_in": e["seen"], "of_tries": e["of"]}
            findings.append(_finding(found, p, p["findings"][e["finding"]], runs_folder) | counted)
    measured = sum(f["counts"] for f in findings)
    if code is None:
        code = UNFINISHED if found["status"] != "done" else PROBLEMS if measured else CLEAN
    return {
        "version": JSON_VERSION, "exit_code": code, "status": found["status"], "error": found["error"],
        **{k: found[k] for k in SAVED}, "tries": found.get("tries", 1), "measured": measured,
        "personas": [
            {"id": id_of(p), "name": p["persona"], "try": p.get("try", 1), "outcome": p["outcome"],
             "completed": p["outcome"] == "completed", "steps": len(p["steps"]), "step_limit": p["step_limit"]}
            for p in found["personas"]
        ],
        "findings": findings, "set_aside": aside,
        "untried": found.get("untried"),  # null if the run did not get to its end
    }


def _finding(found: dict, p: dict, f: dict, runs_folder: Path) -> dict:
    entry = {
        "persona": p["persona"], "try": p.get("try", 1),
        "label": "Persona’s mistake" if f["persona_mistake"] else f["label"],
        "counts": _counts(f),
        **{k: f[k] for k in FINDING if f.get(k) not in (None, "")},
        "screenshot": (runs_folder / found["id"] / folder_of(p) / f["screenshot"]).as_posix(),
    }
    if comment := f.get("comment"):
        entry["model_comment"] = comment["why"]
    return entry


def _counts(f: dict) -> bool:
    return f["label"] == MEASURED and not f["persona_mistake"] and not f.get("set_aside")


def _settings(model: str | None, settings_file: Path, key_file: Path, find_models) -> Settings:
    own = load_settings(settings_file, key_file)
    if model in (None, own.model):
        provider, model = own.provider, own.model
    else:
        added = (s.provider for s in connections_of(settings_file, key_file).models() if s.model == model)
        provider = "gemini" if model in GEMINI else next(added, "ollama")
    return choose_model(provider, model, settings_file, key_file, find_models)


def _persona_ids(names: list[str] | None, store: PersonaStore) -> tuple[str, ...]:
    if not names:
        return USUAL
    everyone = store.all()
    known = {fold(key): p.id for p in everyone for key in (p.id, p.name)}
    for name in names:
        if fold(name.strip()) not in known:
            raise StartError(f"There is no persona named “{name}”. Choose from: {', '.join(p.name for p in everyone)}.")
    return tuple(dict.fromkeys(known[fold(name.strip())] for name in names))


def _check_files(args: argparse.Namespace):
    """A wrong path should not come to light only after minutes of work."""
    for name in (args.json, args.report):
        if name and name != STDOUT:
            path = Path(name)
            if path.is_dir() or not path.parent.is_dir():
                raise StartError(f"The result cannot be saved as {name}. Check that the folder exists.")
    if args.report == STDOUT:
        raise StartError("The report needs a file name.")


def _follow(runs: RunManager, run_id: str):
    """Says what the personas do, until the run is over."""
    told: dict[str, int] = {}
    over = False
    while not over:
        over = runs.wait(run_id, 0.5)  # before looking, so that the last steps are not missed
        for p in runs.get(run_id)["personas"]:
            name, who = folder_of(p), p["persona"] + (f" (try {p['try']})" if p["try"] > 1 else "")
            for s in p["steps"][told.get(name, 0):]:
                target = (s["result"] or {}).get("target") or {}
                what = {"done": "Said it is done", "give_up": "Gave up", "invalid": "No usable answer from the model"}
                label = f": {target['label']}" if target.get("label") else ""
                _say(f"  {who} {s['number']}/{p['step_limit']}  {what.get(s['kind']) or DID.get(s['kind'], s['kind'])}{label}")
            told[name] = len(p["steps"])


def _save(args, runs: RunManager, found: dict, result: dict) -> bool:
    try:
        if args.report:
            compared = runs.comparison(found["id"])
            page = report_file(found, compared if compared and compared["choices"] else None, runs.picture)
            Path(args.report).write_text(page, encoding="utf-8")
            _say(f"Report: {args.report}")
        if args.json and args.json != STDOUT:
            Path(args.json).write_text(_as_json(result) + "\n", encoding="utf-8")
            _say(f"JSON: {args.json}")
    except OSError as e:
        _say(f"The result could not be saved: {e}. The run itself is kept in {found['id']}.")
        return False
    return True


def not_started(args, error: str, code: int = UNFINISHED) -> int:
    """A script that asked for JSON gets JSON, whatever happened."""
    _say(error)
    result = _as_json({"version": JSON_VERSION, "exit_code": code, "status": "not_started", "error": error})
    if args.json == STDOUT:
        print(result)
    elif args.json:
        try:
            Path(args.json).write_text(result + "\n", encoding="utf-8")
        except OSError:
            pass  # most likely the very reason it did not start
    return code


def _as_json(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False, indent=2)


def _as_text(result: dict) -> str:
    lines = [""]
    several = result["tries"] > 1
    for p in result["personas"]:
        outcome = OUTCOMES.get(p["outcome"], "did not finish")
        which = f", try {p['try']}," if several else ""
        lines.append(f"{p['name']}{which} {outcome} ({p['steps']} step{'' if p['steps'] == 1 else 's'}).")
    if several:
        lines.append("")
        for name in dict.fromkeys(p["name"] for p in result["personas"]):
            finished = [p for p in result["personas"] if p["name"] == name and p["outcome"] not in CUT_OFF]
            lines.append(f"{name} reached the success sign in {sum(p['completed'] for p in finished)} of {_tries(len(finished))}.")
    for f in result["findings"]:
        which = f", try {f['try']}" if several else ""
        lines += ["", f"[{f['label']}] {f['persona']}{which}, step {f['step']}: {f['message']}"]
        if f.get("seen_in"):
            lines.append(f"  Seen in {f['seen_in']} of {_tries(f['of_tries'])}")
        if f.get("fix"):
            lines.append(f"  Fix: {f['fix']}")
        lines.append(f"  Picture: {f['screenshot']}")
    lines.append("")
    if result["status"] == "stopped":
        lines.append("The run was stopped.")
    elif result["status"] != "done":
        lines.append(f"The run did not finish. {result['error']}")
    elif not result["measured"]:
        lines.append("Nothing was measured. That does not prove the site has no problems.")
    if result["measured"]:
        lines.append(f"{result['measured']} measured finding{'' if result['measured'] == 1 else 's'}.")
    return "\n".join(map(_plain, lines))


def _tries(n: int) -> str:
    return f"{n} {'try' if n == 1 else 'tries'}"


def _say(text: str):
    print(_plain(text), file=sys.stderr, flush=True)


def _plain(text: str) -> str:
    """Sites and the model wrote some of this. It must not be able to steer the terminal."""
    return "".join(c if c.isprintable() else " " for c in text)
