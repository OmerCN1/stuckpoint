"""Whole sessions driven by replies recorded from a real qwen3-vl:8b run."""
import json
import threading
import time

import pytest

from stuckpoint.measure import SuccessSign
from stuckpoint.coordinates import YX
from stuckpoint.model import KeyRefused, ModelError, QuotaReached
from stuckpoint.comment import COMMENT_SCHEMA
from stuckpoint.personas import MERT, NERMIN
from stuckpoint.session import SignAlreadyPresent, run_persona, run_session

SIGN = SuccessSign("Siparişiniz alındı")


IDENTITY = {"name": "Deneme Kisi", "address": "Ornek Sokak 5"}


@pytest.fixture(autouse=True)
def quick_pages(monkeypatch):
    """The test page answers at once, so dead clicks need no long wait. test_browser keeps the real one."""
    monkeypatch.setattr("stuckpoint.browser.RESPONSE_WAIT", 0.4)


def run(open_driver, site, ask, tmp_path, limit=20, sign=SIGN):
    driver = open_driver(site.url + "/checkout.html", IDENTITY)
    return run_session(driver, ask, sign, limit, tmp_path)


def kinds(result):
    return [f.kind for f in result.findings]


def test_false_done_claim_is_caught(open_driver, site, recording, tmp_path):
    r = run(open_driver, site, recording("false_done"), tmp_path)
    assert r.outcome == "claimed_done" and len(r.steps) == 4
    assert kinds(r) == ["claimed_done_without_sign"]


def test_dead_button_and_step_limit_are_measured(open_driver, site, recording, tmp_path):
    r = run(open_driver, site, recording("step_limit"), tmp_path, limit=10)
    assert r.outcome == "step_limit" and len(r.steps) == 10
    assert kinds(r) == ["repeated_click"] and "limit of 10 steps" in r.findings[0].message
    assert r.findings[0].place == "Siparişi tamamla" and "8 times" in r.findings[0].message


def test_completion_is_decided_by_the_sign_not_the_model(open_driver, site, recording, tmp_path):
    r = run(open_driver, site, recording("completed"), tmp_path)
    assert r.outcome == "completed"
    assert len(r.steps) == 12  # stops on the sign, before the model's own "done"
    assert kinds(r) == ["repeated_click"]


def test_run_folder_holds_log_and_screenshots(open_driver, site, recording, tmp_path):
    r = run(open_driver, site, recording("false_done"), tmp_path)
    log = json.loads((tmp_path / "log.json").read_text())
    assert log["outcome"] == "claimed_done" and len(log["steps"]) == 4
    assert log["findings"][0]["label"] == "Measured"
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
    r = run(open_driver, site, lambda *_: "broken", tmp_path, limit=3)
    assert r.outcome == "step_limit"
    assert [s.kind for s in r.steps] == ["invalid"] * 3 and r.steps[0].error


def test_giving_up_ends_the_session(open_driver, site, tmp_path):
    r = run(open_driver, site, lambda *_: '{"thought":"Olmuyor","action":"give_up"}', tmp_path)
    assert r.outcome == "gave_up" and len(r.steps) == 1
    (f,) = r.findings
    assert f.kind == "gave_up" and f.label == "Unclear" and "“Siparişi tamamla”" in f.message


def failing(*_):
    raise ModelError("cevap yok")


def test_a_model_that_keeps_failing_ends_the_session_without_findings(open_driver, site, tmp_path):
    r = run(open_driver, site, failing, tmp_path)
    assert r.outcome == "model_error" and r.findings == [] and len(r.steps) == 3
    assert r.steps[0].error == "cevap yok" and (tmp_path / "log.json").exists()


def test_one_model_failure_does_not_end_the_session(open_driver, site, recording, tmp_path):
    good, calls = recording("false_done"), []

    def ask(*args):
        calls.append(1)
        return failing() if len(calls) == 2 else good(*args)

    r = run(open_driver, site, ask, tmp_path)
    assert r.outcome == "claimed_done" and [s.kind for s in r.steps].count("invalid") == 1


class FakeClient:
    """Replays recorded replies and keeps the pictures it was shown."""

    def __init__(self, ask):
        self.replay, self.pictures = ask, []

    def ask(self, system, user, picture, schema=None):
        if schema is COMMENT_SCHEMA:
            self.comment_prompt = user
            return self.comment
        self.pictures.append(picture)
        return self.replay(picture, [])

    comment = json.dumps({"struggled": True, "why": "The button did not respond.", "fix": "Show what is missing."})


def test_nermin_is_shown_the_blurred_picture_and_the_clear_one_is_saved(
    chromium, site, recording, tmp_path
):
    c = FakeClient(recording("false_done"))
    r = run_persona(chromium, c, NERMIN, site.url + "/checkout.html", "Sipariş ver", SIGN, tmp_path)
    clear = (tmp_path / r.steps[0].screenshot).read_bytes()
    assert c.pictures[0] == NERMIN.view(clear) != clear
    typed = [s.result.typed for s in r.steps if s.kind == "type"]
    assert typed == [NERMIN.identity["name"], NERMIN.identity["address"]]
    log = json.loads((tmp_path / "log.json").read_text())
    assert log["persona"] == "Nermin" and log["steps"][0]["seconds"] >= 0


def test_mert_runs_out_of_steps_after_ten(chromium, site, recording, tmp_path):
    c = FakeClient(recording("step_limit"))
    r = run_persona(chromium, c, MERT, site.url + "/checkout.html", "Sipariş ver", SIGN, tmp_path)
    assert r.outcome == "step_limit" and len(r.steps) == 10
    (f,) = r.findings  # one problem, one finding, with the comment inside
    assert f.kind == "repeated_click"
    assert f.comment == {"label": "Model’s comment", "why": "The button did not respond.", "fix": "Show what is missing."}
    assert json.loads((tmp_path / "log.json").read_text())["findings"][0]["comment"] == f.comment
    assert "not completed" in c.comment_prompt


def test_comment_stands_alone_when_nothing_on_the_site_was_measured(chromium, site, recording, tmp_path):
    c = FakeClient(recording("false_done"))
    r = run_persona(chromium, c, MERT, site.url + "/checkout.html", "Sipariş ver", SIGN, tmp_path)
    assert kinds(r) == ["claimed_done_without_sign", "comment"]
    assert r.findings[0].comment is None and r.findings[1].label == "Model’s comment"


def test_a_complaint_about_readable_text_is_kept_apart_from_the_findings(chromium, site, recording, tmp_path):
    c = FakeClient(recording("false_done"))
    c.comment = json.dumps({"struggled": True, "why": "The text is small and pale.", "fix": "Make it bigger."})
    r = run_persona(chromium, c, MERT, site.url + "/checkout.html", "Sipariş ver", SIGN, tmp_path)
    assert [(f.kind, f.set_aside) for f in r.findings] == [("claimed_done_without_sign", False), ("comment", True)]
    log = json.loads((tmp_path / "log.json").read_text())
    assert log["findings"][1]["set_aside"] and log["final_text"] == {"hard": [], "doubtful": []}


@pytest.mark.parametrize(
    "comment", ["broken", '{"struggled": false, "why": "It was easy", "fix": ""}', '{"struggled": true}']
)
def test_no_complaint_or_a_broken_comment_adds_no_finding(chromium, site, recording, tmp_path, comment):
    c = FakeClient(recording("false_done"))
    c.comment = comment
    r = run_persona(chromium, c, MERT, site.url + "/checkout.html", "Sipariş ver", SIGN, tmp_path)
    assert kinds(r) == ["claimed_done_without_sign"]


def test_log_can_be_followed_while_the_session_runs(open_driver, site, recording, tmp_path):
    replay, seen = recording("false_done"), []

    def ask(*args):
        seen.append(json.loads((tmp_path / "log.json").read_text()))
        return replay(*args)

    run(open_driver, site, ask, tmp_path)
    assert [len(log["steps"]) for log in seen] == [0, 1, 2, 3]
    assert seen[2]["outcome"] is None and seen[2]["current"] == {"number": 3, "screenshot": "step-03.png"}
    assert json.loads((tmp_path / "log.json").read_text())["current"] is None


def test_stopping_does_not_wait_for_the_model(chromium, site, tmp_path):
    stop, release = threading.Event(), threading.Event()

    class SlowClient:
        def ask(self, *args):
            threading.Timer(0.3, stop.set).start()
            release.wait(30)

    start = time.monotonic()
    r = run_persona(
        chromium, SlowClient(), MERT, site.url + "/checkout.html", "Sipariş ver", SIGN, tmp_path, stop.is_set
    )
    release.set()
    assert r.outcome == "stopped" and r.findings == [] and time.monotonic() - start < 5


def test_reaching_the_link_to_another_site_can_be_the_goal(open_driver, site, other_site, tmp_path):
    driver = open_driver(f"{site.url}/actions.html?other={other_site.url}")
    reply = json.dumps({"thought": "Bağlantıya basıyorum", "action": "click", "x": 100, "y": 193})
    r = run_session(driver, lambda *_: reply, SuccessSign(other_site.url + "/thanks.html"), 5, tmp_path)
    assert r.outcome == "completed" and len(r.steps) == 1 and r.findings == []
    assert other_site.hits == []


@pytest.mark.parametrize("stop", [QuotaReached("daily limit"), KeyRefused("key")])
def test_a_model_that_will_not_answer_again_ends_the_session_at_once(open_driver, site, tmp_path, stop):
    def ask(*_):
        raise stop

    r = run(open_driver, site, ask, tmp_path)
    assert r.outcome == "model_stop" and r.steps == [] and r.findings == []
    log = json.loads((tmp_path / "log.json").read_text())
    assert log["outcome"] == "model_stop" and log["model_message"] == str(stop)


def test_a_model_that_writes_y_first_clicks_the_right_place(chromium, site, tmp_path):
    class Google(FakeClient):
        convention = YX

        def ask(self, system, user, picture, schema=None):
            if schema is COMMENT_SCHEMA:
                return self.comment
            assert schema is YX.schema and "[y, x]" in system
            return '{"thought":"Adres alanı","action":"type","point":[385,287],"text":"a"}'

    r = run_persona(chromium, Google(None), MERT, site.url + "/checkout.html", "Sipariş ver", SIGN, tmp_path)
    assert (r.steps[0].x, r.steps[0].y) == (287, 385) and r.steps[0].result.target.label == "Adres"


@pytest.mark.parametrize(
    "thought, kind, persona_mistake",
    [("I see the email address. I will click Copy.", "repeated_click", False),
     ("I will click Email.", "missed_click", True)],
)
def test_a_dead_button_is_the_sites_fault_unless_another_control_was_named(
    open_driver, site, tmp_path, thought, kind, persona_mistake
):
    driver = open_driver(site.url + "/copy.html")
    reply = json.dumps({"thought": thought, "action": "click", "x": 100, "y": 50})
    r = run_session(driver, lambda *_: reply, SuccessSign("Copied"), 4, tmp_path)
    f = r.findings[0]
    assert (f.kind, f.label, f.persona_mistake) == (kind, "Measured", persona_mistake)
