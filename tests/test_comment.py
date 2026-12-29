import json

import pytest

from stuckpoint.browser import Result, Target
from stuckpoint.comment import READABLE, add_comment, build_comment_prompt
from stuckpoint.measure import Finding, StepRecord
from stuckpoint.personas import NERMIN

SMALL = "My eyes are weak, so I struggled to read the small and pale text."


def steps(*texts):
    result = Result(True, Target("b", "Devam", True, False))
    return [StepRecord(i, "click", "", "/", result, "s.png", hard_to_read=t) for i, t in enumerate(texts, 1)]


def found(kind):
    return Finding(kind, "Measured", f"finding {kind}", "", "/", 1, "s.png", "", "")


def reply(why):
    return json.dumps({"struggled": True, "why": why, "fix": "Repair it."})


def test_a_complaint_about_text_that_is_fine_says_so():
    (f,) = add_comment(reply(SMALL), [], steps([], []))
    assert f.label == "Model’s comment" and f.message == SMALL and f.note == READABLE


@pytest.mark.parametrize("why, about_text", [
    ("The writing under the form was hard for me to read.", True),
    ("I couldn’t read the labels.", True),
    ("The text is too pale.", True),
    ("The words on the button did not say what would happen.", False),
    ("I could not see where to go next.", False),
])
def test_complaints_about_text_are_told_from_others(why, about_text):
    (f,) = add_comment(reply(why), [], steps([]))
    assert bool(f.note) is about_text


@pytest.mark.parametrize("why, texts", [
    ("I overlooked the checkbox.", ([], [])),  # not about text
    ("The box was very small.", ([], [])),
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
    other = add_comment(reply("The button did not respond."), findings, steps([{"text": "x"}]))
    assert [bool(f.comment) for f in other] == [True, False, False]


def test_a_comment_is_not_hung_on_a_page_check_it_does_not_mention():
    f = add_comment(reply("The path was too long."), [found("page_error"), found("hard_to_read")], steps([]))
    assert [x.kind for x in f] == ["page_error", "hard_to_read", "comment"]


def test_the_model_is_not_told_what_the_page_checks_found():
    _, user = build_comment_prompt(NERMIN, "task", steps([]), "completed",
                                   [found(k) for k in ("repeated_click", "page_error", "hard_to_read", "gave_up")])
    assert "finding repeated_click" in user and "gave_up" not in user and "page_error" not in user and "hard_to_read" not in user
