import json

import pytest

from stuckpoint.browser import Result, Target
from stuckpoint.comment import READABLE, add_comment, build_comment_prompt
from stuckpoint.measure import Finding, StepRecord
from stuckpoint.personas import NERMIN

SMALL = "Gözlerim zayıf olduğu için küçük ve soluk yazıları okumakta zorlandım."


def steps(*texts):
    result = Result(True, Target("b", "Devam", True, False))
    return [StepRecord(i, "click", "", "/", result, "s.png", hard_to_read=t) for i, t in enumerate(texts, 1)]


def found(kind):
    return Finding(kind, "Ölçüldü", f"bulgu {kind}", "", "/", 1, "s.png", "", "")


def reply(why):
    return json.dumps({"struggled": True, "why": why, "fix": "Düzelt."})


def test_a_complaint_about_text_that_is_fine_says_so():
    (f,) = add_comment(reply(SMALL), [], steps([], []))
    assert f.label == "Modelin yorumu" and f.message == SMALL and f.note == READABLE


@pytest.mark.parametrize("why, texts", [
    ("Onay kutusunu gözden kaçırdım.", ([], [])),  # not about text
    ("Kutu çok küçüktü.", ([], [])),
    (SMALL, ([], None)),  # one picture was not measured
    (SMALL, ([], [{"text": "x"}])),  # and here there is such a text
])
def test_nothing_is_said_when_the_measurement_does_not_answer_it(why, texts):
    (f,) = add_comment(reply(why), [], steps(*texts))
    assert f.note == ""


def test_a_comment_goes_to_the_finding_it_is_about():
    findings = [found("repeated_click"), found("page_error"), found("hard_to_read")]
    about_text = add_comment(reply(SMALL), findings, steps([{"text": "x"}]))
    assert [bool(f.comment) for f in about_text] == [False, False, True]
    other = add_comment(reply("Düğme cevap vermedi."), findings, steps([{"text": "x"}]))
    assert [bool(f.comment) for f in other] == [True, False, False]


def test_a_comment_is_not_hung_on_a_page_check_it_does_not_mention():
    f = add_comment(reply("Yol çok uzundu."), [found("page_error"), found("hard_to_read")], steps([]))
    assert [x.kind for x in f] == ["page_error", "hard_to_read", "comment"]


def test_the_model_is_not_told_what_the_page_checks_found():
    _, user = build_comment_prompt(NERMIN, "görev", steps([]), "completed",
                                   [found(k) for k in ("repeated_click", "page_error", "hard_to_read", "gave_up")])
    assert "bulgu repeated_click" in user and "gave_up" not in user and "page_error" not in user and "hard_to_read" not in user
