"""What two runs say about a fix. The logs are made by the real measuring rules from made-up steps."""
from dataclasses import asdict, replace

import pytest

from stuckpoint.browser import PageError, Result, Target
from stuckpoint.compare import GONE, NEW, STILL, UNPROVEN, compare_runs
from stuckpoint.measure import StepRecord, find_problems

ORDER = Target("b1", "Order", interactive=True, editable=False)
BOX = Target("c1", "I accept", interactive=True, editable=False)
FIELD = Target("i1", "Card number", interactive=True, editable=True)
PAGE = "http://127.0.0.1:3000/checkout"
TINY = {"text": "Terms", "small": True, "pale": False, "px": 9, "contrast": 8, "x": 100, "y": 200}


def press(target=ORDER, changed=False, kind="click", url=PAGE, hard=None, **more):
    more.setdefault("intent", "match")
    return StepRecord(1, kind, "thought", url, Result(changed, target, **more), "", x=300, y=400, hard_to_read=hard or [])


def log(*steps, outcome="gave_up", name="Nermin", readable=None, **more):
    steps = [replace(s, number=i, screenshot=f"step-{i:02}.png") for i, s in enumerate(steps, 1)]
    return {
        "persona": name, "persona_id": name.lower(), "blur": 0, "mouse": True, "viewport": [1280, 800], "step_limit": 20,
        "outcome": outcome, "steps": [asdict(s) for s in steps],
        "findings": [asdict(f) for f in find_problems(steps, outcome)], "readable": readable or {}, **more,
    }


def compare(before, after):
    as_list = lambda logs: {"personas": logs if isinstance(logs, list) else [logs]}
    return compare_runs(as_list(before), as_list(after))


def only(before, after):
    (problem,) = compare(before, after)["problems"]
    return problem


DEAD = [press()] * 3
WORKS = press(changed=True)


def test_a_control_that_works_after_the_same_steps_is_gone():
    p = only(log(*DEAD), log(WORKS, outcome="completed"))
    assert p["status"] == GONE and "after the same steps" in p["why"] and p["who"] == ["Nermin"]
    assert p["before"]["screenshot"] == "step-03.png" and p["before"]["spot"] == [300, 400]
    assert p["after"]["screenshot"] == "final.png"  # what came of the press


def test_a_control_that_is_dead_again_is_still_there():
    p = only(log(*DEAD), log(*DEAD, press()))
    assert p["status"] == STILL and "4 times" in p["message"] and p["before"] and p["after"]


def test_reaching_the_end_another_way_does_not_prove_a_fix():
    """The shop of the benchmark: with the box ticked first, the broken button works."""
    p = only(log(*DEAD), log(press(BOX, changed=True), WORKS, outcome="completed"))
    assert p["status"] == UNPROVEN and "steps before it were different" in p["why"]


def test_a_control_nobody_used_proves_nothing():
    p = only(log(*DEAD), log(press(BOX, changed=True), outcome="completed"))
    assert p["status"] == UNPROVEN and "Nobody used" in p["why"] and p["after"] is None


def test_a_control_pressed_in_vain_less_often_is_not_gone():
    p = only(log(*DEAD), log(press(), WORKS, outcome="completed"))
    assert p["status"] == UNPROVEN and "too few times" in p["why"]


def test_pressing_again_while_the_new_warning_is_on_the_page_is_no_dead_control():
    warned = log(WORKS, press(), press(BOX, True), WORKS, outcome="completed")
    assert only(log(*DEAD), warned)["status"] == GONE


def test_another_control_with_the_same_name_is_not_taken_for_it():
    first, second = (Target(k, "Add", True, False, twins=1) for k in ("b1", "b2"))
    p = only(log(*[press(first)] * 3), log(press(second, changed=True), outcome="completed"))
    assert p["status"] == UNPROVEN
    moved = Target("9.b1", "Order", True, False)  # the only one of its name, so a new place does not matter
    assert only(log(*DEAD), log(press(moved, changed=True), outcome="completed"))["status"] == GONE


def test_a_problem_only_in_the_later_run_is_new():
    p = only(log(WORKS, outcome="completed"), log(*DEAD))
    assert p["status"] == NEW and p["before"] is None and p["after"]


def test_what_was_typed_before_counts_too():
    typed = [press(FIELD, True, "type", typed=text) for text in ("1111", "2222")]
    assert only(log(typed[0], *DEAD), log(typed[0], WORKS, outcome="completed"))["status"] == GONE
    assert only(log(typed[0], *DEAD), log(typed[1], WORKS, outcome="completed"))["status"] == UNPROVEN


def test_one_problem_met_by_two_personas_is_one():
    before = [log(*DEAD), log(*DEAD, name="Mert")]
    p = only(before, [log(WORKS, outcome="completed"), log(*DEAD, name="Mert")])
    assert p["status"] == STILL and p["who"] == ["Mert"]
    assert only(before, before)["who"] == ["Nermin", "Mert"]


def test_only_a_persona_with_the_same_window_and_mouse_can_show_a_fix():
    phone = {"name": "Elif", "viewport": [390, 844]}
    before = [log(*DEAD), log(press(BOX, True), outcome="completed", **phone)]
    after = [log(press(BOX, True), outcome="completed"), log(WORKS, outcome="completed", **phone)]
    assert only(before, after)["status"] == UNPROVEN


def test_an_answer_that_came_into_sight_is_gone():
    out = press(changed=True, unseen=("Table is taken",))
    before = log(out, out)
    assert only(before, log(WORKS, outcome="completed"))["status"] == GONE
    p = only(before, log(out, press(BOX, True), outcome="completed"))
    assert p["status"] == UNPROVEN and "outside the window again" in p["why"]


def test_a_control_the_keyboard_now_reaches_is_gone():
    keys = {"name": "Deniz", "mouse": False}
    before = log(press(reach="unreachable", tabs=9), **keys)
    p = next(p for p in compare(before, log(press(changed=True, reach="reached"), outcome="completed", **keys))["problems"])
    assert p["status"] == GONE and "keyboard got to it" in p["why"]
    assert only(before, log(press(BOX, True, reach="reached"), outcome="completed", **keys))["status"] == UNPROVEN


def test_page_errors_are_told_apart_by_what_they_say():
    a, b = PageError("A broke", False), PageError("B broke", False)
    problems = compare(log(press(BOX, True, errors=(a, b)), outcome="completed"),
                       log(press(BOX, True, errors=(b,)), outcome="completed"))["problems"]
    assert {p["message"]: p["status"] for p in problems} == {
        "On this page, an error occurred: A broke.": GONE, "On this page, an error occurred: B broke.": STILL}
    other = log(press(BOX, True, url=PAGE + "/other"), outcome="completed")
    assert only(log(press(BOX, True, errors=(a,)), outcome="completed"), other)["status"] == UNPROVEN


def test_an_error_of_a_control_needs_the_control_to_be_used_again():
    before = log(press(changed=True, errors=(PageError("A broke", True),)), outcome="completed")
    assert only(before, log(WORKS, outcome="completed"))["status"] == GONE
    assert only(before, log(press(BOX, True), outcome="completed"))["status"] == UNPROVEN


def test_running_out_of_steps_is_gone_only_when_the_same_persona_finishes():
    slow = log(press(BOX, True), outcome="step_limit")
    p = only(slow, log(press(BOX, True), outcome="completed"))
    assert p["status"] == GONE and "reached the success sign after 1 step." in p["why"]
    assert only(slow, log(press(BOX, True), outcome="step_limit"))["status"] == STILL
    assert {p["status"] for p in compare(slow, log(press(BOX, True), outcome="gave_up"))["problems"]} == {UNPROVEN, NEW}


def test_a_field_filled_in_once_is_gone():
    fill = press(FIELD, True, "type", typed="x")
    before = log(fill, fill, fill, outcome="completed")
    assert only(before, log(fill, outcome="completed"))["status"] == GONE
    p = only(before, log(fill, fill, outcome="completed"))
    assert p["status"] == UNPROVEN and "filled in 2 times" in p["why"]


def test_text_is_gone_only_if_the_same_words_were_seen_and_are_fine():
    pale = {**TINY, "text": "Code", "px": 11}
    before = log(press(BOX, True, hard=[TINY, pale]), outcome="completed")
    after = log(press(BOX, True, hard=[pale]), outcome="completed", readable={PAGE: {"Terms": [1, 120, 210]}})
    problems = {p["status"]: p for p in compare(before, after)["problems"]}
    assert set(problems) == {GONE, STILL}
    assert "“Terms” (9 px)" in problems[GONE]["message"] and "Code" in problems[STILL]["message"]
    assert problems[GONE]["before"]["spot"] == [100, 200] and problems[GONE]["after"]["spot"] == [120, 210]
    unseen = log(press(BOX, True), outcome="completed")
    assert only(before, unseen)["status"] == UNPROVEN
    twice = {**before, "readable": {PAGE: {"Terms": [1, 1, 1], "Code": [1, 1, 1]}}}
    seen = {**unseen, "readable": twice["readable"]}
    assert only(twice, seen)["status"] == UNPROVEN  # it was there in both forms, so nothing is shown


def test_opinions_and_the_personas_own_mistakes_are_left_out():
    done_early = log(press(BOX, True), outcome="claimed_done")
    assert done_early["findings"][0]["persona_mistake"]
    assert compare(done_early, log(WORKS, outcome="completed"))["problems"] == []


def test_personas_with_other_limits_are_named_and_not_compared():
    before = [log(*DEAD), log(*DEAD, name="Mert", step_limit=10)]
    found = compare(before, [log(*DEAD), log(WORKS, name="Mert", step_limit=20, outcome="completed")])
    assert found["left_out"] == ["Mert"] and [p["persona"] for p in found["people"]] == ["Nermin"]


@pytest.mark.parametrize("missing", [("mouse", "readable", "viewport"), ("persona_id",)])
def test_older_logs_can_be_compared(missing):
    old, new = ({k: v for k, v in log(*DEAD).items() if k not in missing} for _ in range(2))
    assert only(old, new)["status"] == STILL
