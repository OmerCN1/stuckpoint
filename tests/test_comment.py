import json

import pytest

from stuckpoint.browser import Result, Target
from stuckpoint.comment import DOUBTFUL, READABLE, add_comment, build_comment_prompt
from stuckpoint.measure import Finding, StepRecord
from stuckpoint.personas import NERMIN

SMALL = "My eyes are weak, so I struggled to read the small and pale text."


CLEAR = {"hard": [], "doubtful": []}


def steps(*texts, doubtful=()):
    result = Result(True, Target("b", "Devam", True, False))
    return [StepRecord(i, "click", "", "/", result, "s.png", hard_to_read=t, doubtful_text=[*doubtful]) for i, t in enumerate(texts, 1)]


def found(kind):
    return Finding(kind, "Measured", f"finding {kind}", "", "/", 1, "s.png", "", "")


def reply(why):
    return json.dumps({"struggled": True, "why": why, "fix": "Repair it."})


def test_a_complaint_about_text_that_is_fine_is_set_aside_and_says_why():
    (f,) = add_comment(reply(SMALL), [], steps([], []), CLEAR)
    assert f.label == "Model’s comment" and f.message == SMALL and f.note == READABLE and f.set_aside


@pytest.mark.parametrize("why", [
    # Three real comments on a site with readable text.
    "The text at the top and the navigation links are small and pale against the dark blue background, making them very difficult for my eyes to read.",
    "The text on the menu and the labels like the email address are small and pale against the blue background, which made them difficult for my poor eyesight to read easily.",
    "The text in the top menu and for the email address was quite small and pale against the blue background, which made it hard for my eyes to read.",
    "The text is tiny. I struggled to read it.",
])
def test_a_complaint_only_about_text_is_set_aside(why):
    assert [f.set_aside for f in add_comment(reply(why), [], steps([]), CLEAR)] == [True]


@pytest.mark.parametrize("why", [
    "The text was hard for me to read and I could not find where to buy a ticket.",
    "The text is small. The menu confused me.",
    "I struggled with the small text and the green button did not respond.",
    "The text in the picture is pale.",  # not measured
    "The letters are thin and hard to read.",  # nor is this
])
def test_a_complaint_that_says_more_stays_a_finding(why):
    (f,) = add_comment(reply(why), [], steps([]), CLEAR)
    assert not f.set_aside and f.note == READABLE


def test_a_complaint_stays_a_finding_when_some_text_could_not_be_judged():
    (f,) = add_comment(reply(SMALL), [], steps([], [], doubtful=["Over a photo"]), CLEAR)
    assert not f.set_aside and f.note == DOUBTFUL + "“Over a photo”."


@pytest.mark.parametrize("last", [None, {"hard": [{"text": "x"}], "doubtful": []}])
def test_the_last_page_counts_too(last):
    (f,) = add_comment(reply(SMALL), [], steps([]), last)
    assert not f.set_aside and f.note == ""


def test_a_run_recorded_before_doubtful_text_was_kept_sets_nothing_aside():
    old = [StepRecord(1, "click", "", "/", None, "s.png", hard_to_read=[])]
    assert not add_comment(reply(SMALL), [], old, CLEAR)[0].set_aside


def test_a_comment_set_aside_is_not_hung_on_a_finding():
    stuck, comment = add_comment(reply(SMALL), [found("repeated_click")], steps([]), CLEAR)
    assert stuck.comment is None and comment.set_aside


@pytest.mark.parametrize("why, about_text", [
    ("The writing under the form was hard for me to read.", True),
    ("I couldn’t read the labels.", True),
    ("The text is too pale.", True),
    ("The words on the button did not say what would happen.", False),
    ("I could not see where to go next.", False),
])
def test_complaints_about_text_are_told_from_others(why, about_text):
    (f,) = add_comment(reply(why), [], steps([]), CLEAR)
    assert bool(f.note) is about_text


@pytest.mark.parametrize("why, texts", [
    ("I overlooked the checkbox.", ([], [])),  # not about text
    ("The box was very small.", ([], [])),
    (SMALL, ([], None)),  # one picture was not measured
    (SMALL, ([], [{"text": "x"}])),  # and here there is such a text
])
def test_nothing_is_said_when_the_measurement_does_not_answer_it(why, texts):
    (f,) = add_comment(reply(why), [], steps(*texts), CLEAR)
    assert f.note == "" and not f.set_aside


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
