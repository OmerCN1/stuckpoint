"""Several tries of one persona, counted together. The logs come from the real measuring rules."""
from stuckpoint.browser import PageError
from stuckpoint.compare import GONE, STILL, UNPROVEN, compare_runs
from stuckpoint.repeats import repeated
from tests.test_compare import BOX, DEAD, FIELD, TINY, WORKS, log, press


def tries(*logs):
    return [{**one, "try": i, "folder": one["persona_id"] + (f".{i}" if i > 1 else "")} for i, one in enumerate(logs, 1)]


def problem(before, after):
    (only,) = compare_runs({"personas": before}, {"personas": after})["problems"]
    return only


FINE = log(WORKS, outcome="completed")
ELSEWHERE = log(press(BOX, changed=True), outcome="completed")
STUCK = log(*DEAD)
SLOW = log(press(BOX, True), outcome="step_limit")


def test_the_same_problem_is_one_finding_with_a_count():
    found = repeated(tries(STUCK, FINE, log(press(BOX, True), *DEAD, press()), ELSEWHERE, log(press(), outcome="gave_up")))
    entry = found["findings"][0]
    assert (entry["seen"], entry["of"], entry["tries"], entry["try"]) == (2, 5, [1, 3], 1)
    assert entry["others"] == {"fine": 1, "vain": 1, "unused": 1}
    (who,) = found["people"]
    assert (who["finished"], who["completed"]) == (5, 2)


def test_a_try_that_was_cut_off_is_not_counted():
    found = repeated(tries(STUCK, FINE, log(press(BOX, True), outcome="stopped")))
    assert found["people"][0]["finished"] == 2 and (found["findings"][0]["seen"], found["findings"][0]["of"]) == (1, 2)
    cut = {**STUCK, "outcome": "stopped"}
    (entry,) = repeated(tries(FINE, cut))["findings"]
    assert (entry["seen"], entry["of"], entry["tries"]) == (0, 1, [2])


def test_different_problems_and_personas_stay_apart():
    fill = press(FIELD, True, "type", typed="x")
    found = repeated(tries(STUCK, log(fill, fill, fill, outcome="completed"), log(*DEAD, name="Mert"), STUCK))["findings"]
    assert sorted((e["persona_id"], e["seen"]) for e in found) == [("mert", 1), ("nermin", 1), ("nermin", 2)]


def test_problems_come_before_opinions_and_opinions_are_never_merged():
    said = {"kind": "comment", "label": "Model’s comment", "message": "Small.", "persona_mistake": False, "comment": None,
            "place": "", "url": "", "step": 1, "set_aside": False}
    with_comment = {**FINE, "findings": [said]}
    found = repeated(tries(with_comment, with_comment, STUCK, {**FINE, "findings": [{**said, "set_aside": True}]}))["findings"]
    assert [e["opinion"] for e in found] == [False, True, True]


def test_page_errors_and_pale_text_are_counted_without_a_control():
    bad = log(press(BOX, True, errors=(PageError("A broke", False),), hard=[TINY]), outcome="completed")
    found = repeated(tries(bad, bad, ELSEWHERE))["findings"]
    assert [(e["seen"], e["others"]) for e in found] == [(2, None), (2, None)]


def test_a_control_the_keyboard_sometimes_reaches():
    keys = {"name": "Deniz", "mouse": False}
    missed = log(press(reach="unreachable", tabs=9), **keys)
    (entry,) = [e for e in repeated(tries(missed, log(press(changed=True, reach="reached"), outcome="completed", **keys),
                                          log(press(BOX, True, reach="reached"), outcome="completed", **keys)))["findings"]]
    assert entry["seen"] == 1 and entry["others"] == {"fine": 1, "vain": 0, "unused": 1}


def test_the_personas_own_mistakes_come_after_problems_of_the_site():
    early = log(press(BOX, True), outcome="claimed_done")
    found = repeated(tries(early, early, STUCK))["findings"]
    assert [(e["mistake"], e["seen"]) for e in found] == [(False, 1), (True, 2)]


# ---- Before and after a fix


def test_one_later_try_that_meets_the_problem_is_enough_for_still_there():
    p = problem(tries(STUCK), tries(FINE, STUCK, FINE))
    assert p["status"] == STILL and p["after"]["folder"] == "nermin.2" and p["who"] == ["Nermin"]


def test_a_problem_that_came_and_went_before_is_not_proven_gone():
    p = problem(tries(STUCK, FINE, STUCK), tries(FINE, FINE, FINE))
    assert p["status"] == UNPROVEN and "come and go" in p["why"]
    assert problem(tries(STUCK, STUCK), tries(FINE, FINE))["status"] == GONE


def test_running_out_of_steps_needs_enough_tries_to_be_gone():
    assert problem(tries(SLOW, SLOW, FINE), tries(FINE, FINE, FINE))["status"] == GONE
    one = problem(tries(SLOW, SLOW, FINE), tries(FINE))
    assert one["status"] == UNPROVEN and "rule out luck" in one["why"]
    assert problem(tries(SLOW, FINE, FINE), tries(FINE, FINE, FINE))["status"] == UNPROVEN
    failed = compare_runs({"personas": tries(SLOW)}, {"personas": tries(FINE, log(press(BOX, True)))})["problems"]
    assert next(p for p in failed if "steps" in p["message"])["status"] == UNPROVEN


def test_endings_are_counted_for_runs_with_a_different_number_of_tries():
    (who,) = compare_runs({"personas": tries(STUCK)}, {"personas": tries(FINE, STUCK, FINE)})["people"]
    assert (who["before"]["tries"], who["before"]["completed"]) == (1, 0)
    assert (who["after"]["tries"], who["after"]["completed"]) == (3, 2)
