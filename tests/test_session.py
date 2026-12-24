"""Whole sessions driven by replies recorded from a real qwen3-vl:8b run."""
import json

import pytest

from stuckpoint.measure import SuccessSign
from stuckpoint.session import SignAlreadyPresent, run_session

SIGN = SuccessSign("Siparişiniz alındı")


def run(open_driver, site, ask, tmp_path, limit=20, sign=SIGN):
    return run_session(open_driver(site.url + "/checkout.html"), ask, sign, limit, tmp_path)


def kinds(result):
    return [f.kind for f in result.findings]


def test_false_done_claim_is_caught(open_driver, site, recording, tmp_path):
    r = run(open_driver, site, recording("false_done"), tmp_path)
    assert r.outcome == "claimed_done" and len(r.steps) == 4
    assert kinds(r) == ["claimed_done_without_sign"]


def test_dead_button_and_step_limit_are_measured(open_driver, site, recording, tmp_path):
    r = run(open_driver, site, recording("step_limit"), tmp_path, limit=10)
    assert r.outcome == "step_limit" and len(r.steps) == 10
    assert kinds(r) == ["repeated_click", "step_limit"]
    assert r.findings[0].place == "Siparişi tamamla" and "8 kez" in r.findings[0].message


def test_completion_is_decided_by_the_sign_not_the_model(open_driver, site, recording, tmp_path):
    r = run(open_driver, site, recording("completed"), tmp_path)
    assert r.outcome == "completed"
    assert len(r.steps) == 12  # stops on the sign, before the model's own "done"
    assert kinds(r) == ["repeated_click"]


def test_run_folder_holds_log_and_screenshots(open_driver, site, recording, tmp_path):
    r = run(open_driver, site, recording("false_done"), tmp_path)
    log = json.loads((tmp_path / "log.json").read_text())
    assert log["outcome"] == "claimed_done" and len(log["steps"]) == 4
    assert log["findings"][0]["label"] == "Ölçüldü"
    assert (log["steps"][0]["x"], log["steps"][0]["y"]) == (237, 268)
    for s in r.steps:
        assert (tmp_path / s.screenshot).read_bytes().startswith(b"\x89PNG")
    assert (tmp_path / "final.png").exists()


def test_sign_present_before_the_start_is_refused(open_driver, site, tmp_path):
    def ask(*_):
        pytest.fail("the model must not be asked")

    with pytest.raises(SignAlreadyPresent):
        run(open_driver, site, ask, tmp_path, sign=SuccessSign("Teslimat bilgileri"))


def test_invalid_replies_use_up_steps_and_are_logged(open_driver, site, tmp_path):
    r = run(open_driver, site, lambda *_: "bozuk", tmp_path, limit=3)
    assert r.outcome == "step_limit"
    assert [s.kind for s in r.steps] == ["invalid"] * 3 and r.steps[0].error


def test_giving_up_ends_the_session(open_driver, site, tmp_path):
    r = run(open_driver, site, lambda *_: '{"thought":"Olmuyor","action":"give_up"}', tmp_path)
    assert r.outcome == "gave_up" and len(r.steps) == 1
