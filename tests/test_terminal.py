"""`stuckpoint run`, with a stand-in for the model."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_web import REPAIR, FakeModel

from stuckpoint import __main__, terminal
from stuckpoint.browser import DownloadError
from stuckpoint.connections import Connections
from stuckpoint.model import ModelError
from stuckpoint.runs import RunManager
from stuckpoint.store import PersonaStore

KEY = "test-only-key-0123456789"


@pytest.fixture(autouse=True)
def quick_pages(monkeypatch):
    monkeypatch.setattr("stuckpoint.browser.RESPONSE_WAIT", 0.4)


@pytest.fixture
def model():
    model = FakeModel()
    model.name = "completed"  # gets there once the page is repaired, and is stuck before that
    return model


@pytest.fixture
def repaired(site):
    site.changes["/checkout.html"] = REPAIR


@pytest.fixture
def command(model, site, tmp_path):
    """Runs the command in an empty folder and returns its exit code."""

    def _command(*more, url=site.url + "/checkout.html", sign="Siparişiniz alındı"):
        parser = argparse.ArgumentParser()
        terminal.add_command(parser.add_subparsers())
        args = parser.parse_args(["run", url, "--task", "Sipariş ver", "--success", sign, *more])
        return terminal.run(
            args, tmp_path / "runs", tmp_path / "none.toml", model.make_client, model.list_models,
            tmp_path / "personas.local.json", tmp_path / "gemini-key.txt",
        )

    return _command


def test_a_measured_problem_ends_with_1(command, tmp_path, capsys):
    assert command("--persona", "mert", "--json", str(tmp_path / "result.json")) == 1
    out, err = capsys.readouterr()
    assert "Mert ran out of steps (10 steps)." in out and "[Measured] Mert, step" in out
    assert "1 measured finding." in out
    assert "  Mert 1/10  " in err and "Mert 1/10" not in out
    result = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert (result["version"], result["exit_code"], result["status"], result["measured"]) == (1, 1, "done", 1)
    assert result["task"] == "Sipariş ver" and result["sign"] == "Siparişiniz alındı"
    (mert,) = result["personas"]
    assert mert["id"] == "mert" and mert["outcome"] == "step_limit" and mert["completed"] is False
    (found,) = [f for f in result["findings"] if f["counts"]]
    assert found["kind"] == "repeated_click" and found["model_comment"].startswith("The button did not respond.")
    assert Path(found["screenshot"]).is_file()
    untried = result["untried"]
    assert untried["total"] > untried["used"] > 0
    assert all(c["used"] < c["count"] and c["name"] != found["place"] for c in untried["controls"])


def test_a_model_comment_alone_ends_with_0(command, repaired, capsys):
    assert command("--json", "-") == 0
    result = json.loads(capsys.readouterr().out)  # nothing but JSON there
    assert [p["name"] for p in result["personas"]] == ["Nermin", "Mert"]
    assert all(p["completed"] for p in result["personas"]) and result["measured"] == 0
    assert result["findings"] and not any(f["counts"] for f in result["findings"])


def test_several_tries_are_counted_in_the_text_and_the_json(command, model, tmp_path, capsys):
    model.turns = ["completed", "false_done", "step_limit"]
    assert command("--persona", "mert", "--tries", "3", "--json", str(tmp_path / "result.json")) == 1
    out, err = capsys.readouterr()
    assert "Sends 33 requests to the model at most." in err and "  Mert (try 2) 1/10  " in err
    assert "Mert, try 2, said “done” without the success sign (4 steps)." in out
    assert "Mert reached the success sign in 0 of 3 tries." in out and "  Seen in 2 of 3 tries" in out
    result = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert result["tries"] == 3 and [p["try"] for p in result["personas"]] == [1, 2, 3]
    (found,) = [f for f in result["findings"] if f["counts"]]
    assert (found["kind"], found["seen_in"], found["of_tries"]) == ("repeated_click", 2, 3)
    assert all(Path(f["screenshot"]).is_file() for f in result["findings"])


def finding(**changes):
    return {"kind": "x", "label": "Measured", "message": "m", "fix": "", "place": "", "url": "u", "step": 1,
            "screenshot": "step-01.png", "persona_mistake": False, "set_aside": False, **changes}


def saved_run(*findings, status="done", outcome="completed"):
    return {
        "id": "20270101-120000-abcd", "status": status, "error": "", "url": "u", "task": "t", "sign": "s",
        "provider": "ollama", "model": "m", "size": "laptop", "created": "now",
        "personas": [{"persona": "Mert", "persona_id": "mert", "outcome": outcome, "steps": [{}], "step_limit": 10,
                      "findings": list(findings)}],
    }


@pytest.mark.parametrize(("run", "code"), [
    (saved_run(), 0),
    (saved_run(finding()), 1),
    (saved_run(finding(label="Unclear")), 0),
    (saved_run(finding(persona_mistake=True), outcome="claimed_done"), 0),
    (saved_run(finding(label="Model’s comment", set_aside=True)), 0),
    (saved_run(finding(), status="failed"), 2),
])
def test_only_measured_problems_of_a_finished_run_give_1(run, code):
    assert terminal.summary(run, Path("runs"))["exit_code"] == code


def test_text_from_a_site_cannot_steer_the_terminal():
    run = saved_run(finding(message="a\x1b[2Jb\n::error::c"))
    text = terminal._as_text(terminal.summary(run, Path("runs")))
    assert "\x1b" not in text and "\n::error" not in text


def test_the_report_is_saved_and_the_screen_knows_the_run(command, repaired, model, tmp_path):
    command("--persona", "Mert", "--report", str(tmp_path / "report.html"))
    assert "saved-report" in (tmp_path / "report.html").read_text(encoding="utf-8")
    (run,) = RunManager(tmp_path / "runs", model.make_client, PersonaStore(tmp_path / "p.json")).list()
    assert run["status"] == "done" and run["outcomes"] == [{"persona": "Mert", "outcome": "completed"}]


@pytest.mark.parametrize(("more", "changes", "said"), [
    (["--persona", "Nobody"], {}, "no persona named “Nobody”. Choose from: Nermin, Mert, Elif, Deniz."),
    (["--model", "missing:1b"], {}, "ollama pull missing:1b"),
    (["--model", "gemini-3.5-flash-lite"], {}, "The Gemini key is missing"),
    (["--report", "no-such-folder/report.html"], {}, "cannot be saved as no-such-folder"),
    ([], {"url": "http://"}, "address is not valid"),
    ([], {"url": "http://127.0.0.1:9/"}, "The site did not open"),
    ([], {"sign": "Teslimat bilgileri"}, "already on the page"),
])
def test_what_cannot_start_ends_with_2_and_says_why(command, capsys, tmp_path, more, changes, said):
    assert command("--json", "-", *more, **changes) == 2
    out, err = capsys.readouterr()
    result = json.loads(out)
    assert said in err and said in result["error"]
    assert (result["status"], result["exit_code"]) == ("not_started", 2)
    assert not (tmp_path / "runs").exists()


def test_a_model_that_keeps_failing_ends_with_2(command, model, monkeypatch, capsys):
    def fail(*args, **more):
        raise ModelError("no answer")

    monkeypatch.setattr(model, "ask", fail)
    assert command("--persona", "mert") == 2
    assert "The run did not finish. The model failed to answer" in capsys.readouterr().out


def test_gemini_is_used_when_asked_for_and_the_key_stays_out(command, repaired, model, tmp_path, capsys):
    (tmp_path / "gemini-key.txt").write_text(f"GEMINI_API_KEY={KEY}")
    assert command("--persona", "mert", "--model", "gemini-3.5-flash-lite", "--json", "-") == 0
    out, err = capsys.readouterr()
    assert model.used == ["gemini-3.5-flash-lite"] and json.loads(out)["provider"] == "gemini"
    assert "Screenshots of the site go to gemini" in err and KEY not in out + err


def test_a_model_added_on_the_screen_works_by_its_name(command, repaired, model, tmp_path, capsys):
    Connections(tmp_path / "models.local.json", tmp_path / "gemini-key.txt").add("anthropic", "claude-haiku-5-5", key=KEY)
    assert command("--persona", "mert", "--model", "claude-haiku-5-5", "--json", "-") == 0
    out, err = capsys.readouterr()
    assert model.used == ["claude-haiku-5-5"] and json.loads(out)["provider"] == "anthropic"
    assert "Screenshots of the site go to anthropic" in err and KEY not in out + err


def test_ctrl_c_stops_the_run_and_keeps_what_was_done(command, model, monkeypatch, capsys):
    model.hold.clear()  # the model never answers

    def interrupt(runs, run_id):
        raise KeyboardInterrupt

    monkeypatch.setattr(terminal, "_follow", interrupt)
    assert command("--json", "-") == 130
    result = json.loads(capsys.readouterr().out)
    assert (result["status"], result["exit_code"]) == ("stopped", 130)


def test_a_browser_that_ctrl_c_ended_first_is_no_failure(command, model, monkeypatch, capsys):
    def die(*args):
        raise RuntimeError("the browser is gone")

    def interrupt(runs, run_id):
        raise KeyboardInterrupt

    monkeypatch.setattr("stuckpoint.runs.run_persona", die)
    monkeypatch.setattr(terminal, "_follow", interrupt)
    assert command() == 130
    out, err = capsys.readouterr()
    assert "The run was stopped." in out and "Traceback" not in err


@pytest.mark.parametrize("given", [[], ["--port", "9000", "--no-browser"]])
def test_without_a_command_the_screen_still_opens(monkeypatch, tmp_path, given):
    served = []
    monkeypatch.setattr(sys, "argv", ["stuckpoint", *given])
    monkeypatch.setattr(__main__.uvicorn, "run", lambda app, **more: served.append(more["port"]))
    monkeypatch.setattr(__main__.webbrowser, "open", lambda address: None)
    monkeypatch.setattr(__main__, "get_browser", lambda: None)
    monkeypatch.chdir(tmp_path)
    __main__.main()
    assert served == [int(given[1]) if given else 8765]


def test_the_exit_code_reaches_the_shell(tmp_path):
    done = subprocess.run(
        [sys.executable, "-m", "stuckpoint", "run", "http://", "--task", "t", "--success", "s", "--json", "-"],
        cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).parent.parent)},
    )
    assert done.returncode == 2 and json.loads(done.stdout)["status"] == "not_started"


@pytest.mark.parametrize("error, code", [(DownloadError("No internet."), 2), (KeyboardInterrupt(), 130)])
def test_without_a_browser_a_script_still_gets_json(monkeypatch, tmp_path, capsys, error, code):
    def fail():
        raise error

    monkeypatch.setattr(sys, "argv", ["stuckpoint", "run", "http://x.test", "--task", "t", "--success", "s", "--json", "-"])
    monkeypatch.setattr(__main__, "get_browser", fail)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as e:
        __main__.main()
    result = json.loads(capsys.readouterr().out)
    assert e.value.code == result["exit_code"] == code and result["status"] == "not_started"
