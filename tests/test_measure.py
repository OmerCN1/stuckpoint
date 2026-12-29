from dataclasses import replace

import pytest

from stuckpoint.browser import PageError, Result, Target
from stuckpoint.measure import StepRecord, SuccessSign, find_problems

BUTTON = Target("b1", "Siparişi tamamla", interactive=True, editable=False)
FIELD = Target("i1", "Ad soyad", interactive=True, editable=True)
EMPTY = Target("p1", "", interactive=False, editable=False)
PAGE = "http://127.0.0.1/odeme"


def step(n, target=BUTTON, changed=False, kind="click", url=PAGE, **more):
    more.setdefault("intent", "match")
    return StepRecord(n, kind, f"düşünce {n}", url, Result(changed, target, **more), f"step-{n:02}.png")


def kinds(findings):
    return [f.kind for f in findings]


@pytest.mark.parametrize(
    "sign, text",
    [
        ("Siparişiniz alındı", "Teşekkürler\nSiparişiniz   alındı\n1042"),
        ("siparişiniz alındı", "SİPARİŞİNİZ ALINDI"),
        ("Siparişiniz alındı", "SIPARIŞINIZ ALINDI"),
    ],
)
def test_text_sign_ignores_case_and_spacing(sign, text):
    assert SuccessSign(sign).present(PAGE, text)


def test_text_sign_absent():
    assert not SuccessSign("Siparişiniz alındı").present(PAGE, "Teslimat bilgileri")


@pytest.mark.parametrize(
    "sign, url, expected",
    [
        ("/tamam", "http://a.test/tamam", True),
        ("/tamam", "http://a.test/tamam/?no=5#x", True),
        ("/tamam", "http://a.test/tamam-degil", False),
        ("/tamam?ok=1", "http://a.test/tamam?no=5&ok=1", True),
        ("/tamam?ok=1", "http://a.test/tamam", False),
        ("http://a.test/tamam", "http://a.test/tamam", True),
        ("http://a.test/tamam", "http://b.test/tamam", False),
    ],
)
def test_url_sign(sign, url, expected):
    assert SuccessSign(sign).present(url, "") is expected


def test_empty_sign_is_refused():
    with pytest.raises(ValueError):
        SuccessSign("  ")


def test_three_dead_clicks_are_one_finding():
    found = find_problems([step(i) for i in range(1, 6)], "gave_up")
    assert kinds(found) == ["repeated_click"]
    f = found[0]
    assert f.label == "Measured" and f.place == "Siparişi tamamla"
    assert "5 times" in f.message
    assert (f.step, f.screenshot, f.thought) == (3, "step-03.png", "düşünce 3")


def test_two_dead_clicks_are_not_enough():
    assert find_problems([step(1), step(2)], "completed") == []


def test_clicks_that_change_the_page_do_not_count():
    assert find_problems([step(i, changed=True) for i in range(1, 6)], "completed") == []


def test_dead_clicks_count_across_other_steps():
    steps = [step(1), step(2), step(3, FIELD, True, "type"), step(4)]
    assert kinds(find_problems(steps, "completed")) == ["repeated_click"]


def test_clicking_into_a_text_field_is_not_a_dead_click():
    assert find_problems([step(i, FIELD) for i in range(1, 5)], "completed") == []


def test_blocked_links_to_other_sites_are_not_dead_clicks():
    blocked = Result(False, BUTTON, blocked_url="http://other.test/")
    steps = [StepRecord(i, "click", "", PAGE, blocked, "s.png") for i in range(1, 5)]
    assert kinds(find_problems(steps, "gave_up")) == ["external_link"]


def test_opening_a_list_is_not_a_dead_click():
    city = Target("s1", "Şehir", interactive=True, editable=False, options=("Ankara",))
    assert find_problems([step(i, city) for i in range(1, 5)], "completed") == []


def test_model_failure_is_not_blamed_on_the_site():
    assert find_problems([step(1)], "model_error") == []


def test_same_button_on_different_pages_is_counted_separately():
    steps = [step(1), step(2), step(3, url=PAGE + "2")]
    assert find_problems(steps, "completed") == []


def test_place_without_a_control_is_described_as_such():
    f = find_problems([step(i, EMPTY) for i in range(1, 4)], "gave_up")[0]
    assert "cannot be clicked" in f.message


def test_claiming_done_without_the_sign_is_a_finding():
    found = find_problems([step(1, None, kind="done")], "claimed_done")
    assert kinds(found) == ["claimed_done_without_sign"] and found[0].label == "Measured"


def test_done_without_being_stuck_is_marked_as_a_possible_mistake_of_the_persona():
    alone = find_problems([step(1, None, kind="done")], "claimed_done")[0]
    assert alone.persona_mistake and "may be the persona’s own mistake" in alone.message


def test_what_follows_from_a_dead_button_is_part_of_the_same_finding():
    clicks = [step(i) for i in range(1, 5)]
    (limit,) = find_problems(clicks, "step_limit")
    assert limit.kind == "repeated_click" and "limit of 4 steps" in limit.message
    (done,) = find_problems(clicks + [step(5, None, kind="done")], "claimed_done")
    assert done.kind == "repeated_click" and "said the task was done" in done.message
    assert not done.persona_mistake


def test_an_ending_on_another_page_is_a_finding_of_its_own():
    elsewhere = step(4, None, kind="scroll_down", url=PAGE + "2")
    found = find_problems([step(i) for i in range(1, 4)] + [elsewhere], "step_limit")
    assert kinds(found) == ["repeated_click", "step_limit"]


def test_every_finding_suggests_a_fix():
    found = find_problems([step(i, t) for t in (BUTTON, EMPTY) for i in range(1, 4)], "gave_up")
    assert len(found) == 2 and all(f.fix for f in found)


def test_running_out_of_steps_is_a_finding():
    assert kinds(find_problems([step(1)], "step_limit")) == ["step_limit"]


def back(n, repeat=True):
    return step(n, None, True, "back", repeat=repeat)


def test_going_round_in_circles_is_one_finding():
    (f,) = find_problems([back(1, False)] + [back(i) for i in range(2, 6)], "step_limit")
    assert f.kind == "loop" and f.label == "Measured"
    assert "4 times" in f.message and "Went back" in f.message and "limit of 5 steps" in f.message
    assert f.step == 4  # the third repeat


def test_two_repeats_are_not_a_loop():
    assert find_problems([back(1, False), back(2), back(3)], "completed") == []


def test_a_dead_button_is_not_reported_again_as_a_loop():
    steps = [step(1)] + [step(i, repeat=True) for i in range(2, 7)]
    assert kinds(find_problems(steps, "gave_up")) == ["repeated_click"]


OUT = "https://www.example.org/education"


def test_a_link_to_another_site_is_not_a_failure():
    steps = [step(i, blocked_url=OUT, repeat=i > 1) for i in range(1, 6)]
    for outcome in ("step_limit", "claimed_done", "gave_up"):
        (f,) = find_problems(steps, outcome)
        assert f.kind == "external_link" and not f.persona_mistake
        assert "a link to another site" in f.message and OUT in f.message
    assert find_problems(steps, "completed") == []


def test_success_sign_can_be_the_address_of_another_site():
    sign = SuccessSign("https://www.example.org/education/")
    assert sign.present(OUT, "") and not sign.present(PAGE, "")


def miss(n, target=EMPTY, wanted="Contact", **more):
    return step(n, target, intent="miss", wanted=wanted, **more)


def test_wanting_one_thing_and_hitting_another_is_the_personas_own_miss():
    other = Target("p2", "", interactive=False, editable=False)
    steps = [miss(1), miss(2, other, repeat=True), miss(3, repeat=True), miss(4, other, repeat=True)]
    (f,) = find_problems(steps, "completed")
    assert f.kind == "missed_click" and f.persona_mistake
    assert "“Contact”" in f.message and "4 times" in f.message and "own mistake" in f.message


def test_a_near_miss_without_a_name_is_the_personas_own_too():
    near = Target("p1", "", interactive=False, editable=False, beside="İncele")
    (f,) = find_problems([step(i, near, intent="unsure") for i in range(1, 5)], "completed")
    assert f.kind == "missed_click" and "“İncele”" in f.message


def test_misses_are_no_loop_and_hide_no_ending():
    found = find_problems([miss(i, repeat=i > 1) for i in range(1, 6)], "step_limit")
    assert kinds(found) == ["missed_click", "step_limit"]


def test_a_dead_button_that_was_meant_stays_measured():
    (f,) = find_problems([step(1), step(2, intent="unsure"), step(3, intent="unsure")], "gave_up")
    assert f.kind == "repeated_click" and f.label == "Measured"


@pytest.mark.parametrize("target", [BUTTON, EMPTY])
def test_a_dead_place_nobody_can_say_was_meant_is_unsure(target):
    (f,) = find_problems([step(i, target, intent="unsure") for i in range(1, 4)], "gave_up")
    assert f.kind == "repeated_click" and f.label == "Unclear" and not f.persona_mistake


def test_a_button_that_was_meant_once_is_dead_for_every_press():
    steps = [step(1), miss(2, BUTTON, "Kayıt kodu"), miss(3, BUTTON, "Kayıt kodu")]
    (f,) = find_problems(steps, "gave_up")
    assert f.kind == "repeated_click" and f.label == "Measured" and "3 times" in f.message


def test_a_button_that_was_never_meant_is_a_miss():
    (f,) = find_problems([miss(i, BUTTON, "Contact") for i in range(1, 4)], "completed")
    assert f.kind == "missed_click" and f.persona_mistake


CODE = Target("i2", "Kayıt kodu", interactive=True, editable=True)


def fill(n, target=CODE, typed="4718", **more):
    return step(n, target, True, "type", typed=typed, **more)


def test_filling_one_field_again_and_again_is_one_finding():
    (f,) = find_problems([fill(i, typed=str(i)) for i in range(1, 6)], "step_limit")
    assert f.kind == "refilled" and f.label == "Measured" and f.place == "Kayıt kodu" and f.step == 3
    assert "The field “Kayıt kodu” was filled in 5 times" in f.message and "limit of 5 steps" in f.message


def test_filling_a_field_twice_or_different_fields_is_normal():
    assert find_problems([fill(1), fill(2), fill(3, FIELD)], "completed") == []
    screens = [Target("i1", name, True, True) for name in ("Ad", "Telefon", "Şehir")]  # one after another in one place
    assert find_problems([fill(i, t) for i, t in enumerate(screens, 1)], "completed") == []


def test_typing_that_was_meant_for_another_field_is_not_counted():
    steps = [fill(1), fill(2), fill(3, intent="miss", wanted="Telefon")]
    assert find_problems(steps, "completed") == []


def test_filling_a_field_again_is_not_a_loop_too():
    steps = [fill(i, repeat=i > 1) for i in range(1, 7)]
    assert kinds(find_problems(steps, "gave_up")) == ["refilled"]


GONE = PageError("the server answered “/yer.json” with 404", True)
BROKE = PageError("the page’s code stopped (x is null)", True)


def test_errors_that_come_together_are_one_finding_and_are_told_once():
    (f,) = find_problems([step(1, errors=(GONE, BROKE)), step(2, errors=(GONE, BROKE))], "completed")
    assert f.kind == "page_error" and f.step == 1 and f.label == "Measured"
    assert "When “Siparişi tamamla” was used, an error occurred" in f.message
    assert "404" in f.message and "x is null" in f.message and "showed the persona nothing" in f.message


def test_an_error_while_loading_is_not_blamed_on_the_action():
    (f,) = find_problems([step(1, changed=True, errors=(PageError("the page’s code stopped (y)", False),))], "completed")
    assert "While the page was loading" in f.message and not f.place


def test_the_error_behind_a_dead_button_belongs_to_that_button():
    (f,) = find_problems([step(i, errors=(GONE,)) for i in range(1, 4)], "gave_up")
    assert f.kind == "repeated_click" and "Pressing it caused an error" in f.message and "404" in f.message


def test_a_page_error_does_not_hide_how_the_run_ended():
    found = find_problems([step(1, changed=True, errors=(GONE,))], "step_limit")
    assert kinds(found) == ["step_limit", "page_error"]


def text(name, px=16, contrast=2.0):
    return {"text": name, "small": px < 12, "pale": contrast < 4.5, "px": px, "contrast": contrast, "x": 100, "y": 200}


def test_all_texts_that_are_hard_to_read_are_one_finding_worst_first():
    seen = [text("a", contrast=3.1), text("b", px=11, contrast=1.9), text("c"), text("d", px=10, contrast=9.0)]
    steps = [replace(step(i, changed=True), hard_to_read=seen) for i in (1, 2)]
    (f,) = find_problems(steps, "completed")
    assert f.kind == "hard_to_read" and f.place == "b" and f.spot == (100, 200) and f.step == 1
    assert "“b” (11 px, contrast 1.9), “c” (contrast 2.0), “a” (contrast 3.1) and 1 more" in f.message


def unseen(n, *texts, **more):
    return step(n, changed=True, unseen=texts or ("Saat doldu",), **more)


def end(n, kind, url=PAGE):
    return StepRecord(n, kind, "", url, None, f"step-{n:02}.png")


def test_an_unseen_answer_with_presses_and_a_false_done_is_one_finding():
    steps = [unseen(1)] + [step(i, repeat=i > 2) for i in range(2, 7)] + [end(7, "done")]
    (f,) = find_problems(steps, "claimed_done")
    assert f.kind == "unseen_answer" and f.label == "Measured" and not f.persona_mistake and f.step == 1
    assert f.place == "Siparişi tamamla" and "“Saat doldu”" in f.message and "5 more times" in f.message
    assert "said the task was done" in f.message and "“Saat doldu”. The persona" in f.message
    (f,) = find_problems([unseen(1, "Saat doldu."), end(2, "done")], "claimed_done")
    assert "“Saat doldu.” The persona" in f.message


@pytest.mark.parametrize("steps, outcome", [
    ([unseen(1), end(2, "done")], "claimed_done"),
    ([unseen(1), end(2, "give_up")], "gave_up"),
    ([unseen(1)], "step_limit"),
    ([unseen(1), end(2, "invalid"), step(3), step(4, FIELD, True)], "completed"),
])
def test_an_unseen_answer_counts_when_the_persona_stops_or_presses_again(steps, outcome):
    (f,) = find_problems(steps, outcome)
    assert f.kind == "unseen_answer" and not f.persona_mistake


@pytest.mark.parametrize("steps, outcome", [
    ([unseen(1), step(2, FIELD, True, "type"), end(3, "done")], "completed"),  # it went on
    ([unseen(1), step(2, None, True, "scroll_down")], "completed"),  # it went to look
    ([unseen(1)], "completed"),
    ([unseen(1)], "model_stop"),
    ([unseen(1, target=EMPTY), end(2, "done")], "completed"),
    ([unseen(1, intent="miss", wanted="Kapat"), end(2, "done")], "completed"),
])
def test_a_change_out_of_sight_that_harms_nobody_is_not_reported(steps, outcome):
    assert find_problems(steps, outcome) == []


def test_adding_two_products_is_not_pressing_the_same_control_again():
    rows = [Target(key, "Sepete ekle", True, False) for key in ("a", "b", "c")]
    steps = [replace(unseen(i, f"Sepet: {i}", target=t), x=500, y=100 * i) for i, t in enumerate(rows, 1)]
    assert find_problems(steps, "completed") == []


def test_a_control_whose_path_moved_is_still_the_same():
    steps = [replace(unseen(1), x=500, y=300), replace(step(2, replace(BUTTON, key="b2")), x=504, y=300)]
    assert kinds(find_problems(steps, "completed")) == ["unseen_answer"]


def give_up(n, *controls, url=PAGE):
    return replace(end(n, "give_up", url), controls=list(controls))


def test_giving_up_without_a_known_cause_is_unclear_and_names_what_was_not_tried():
    steps = [step(1, changed=True), give_up(2, "SİPARİŞİ TAMAMLA", "Sergiler", "Kurumsal")]
    (f,) = find_problems(steps, "gave_up")
    assert f.kind == "gave_up" and f.label == "Unclear" and not f.persona_mistake and f.url == PAGE
    assert "at step 2" in f.message and f.message.endswith("never tried: “Sergiler”, “Kurumsal”.")


def test_only_a_few_untried_controls_are_named():
    (f,) = find_problems([give_up(1, *"ABCDEF")], "gave_up")
    assert "“D” and 2 more" in f.message and "“E”" not in f.message
    (f,) = find_problems([end(1, "give_up")], "gave_up")
    assert "never tried" not in f.message and "it tried" in f.fix


def test_giving_up_where_a_problem_was_found_belongs_to_that_problem():
    (f,) = find_problems([step(i) for i in range(1, 4)] + [give_up(4, "Sergiler")], "gave_up")
    assert f.kind == "repeated_click" and f.label == "Measured" and f.message.endswith("The persona gave up.")
    (f,) = find_problems([unseen(1), give_up(2)], "gave_up")
    assert f.kind == "unseen_answer" and f.message.endswith("The persona gave up.")


def test_giving_up_is_not_hung_on_another_page_a_slip_of_the_persona_or_a_page_check():
    stuck = [step(i) for i in range(1, 4)]
    assert kinds(find_problems(stuck + [give_up(4, url=PAGE + "2")], "gave_up")) == ["repeated_click", "gave_up"]
    assert kinds(find_problems([miss(i) for i in range(1, 4)] + [give_up(4)], "gave_up")) == ["missed_click", "gave_up"]
    pale = replace(give_up(1), hard_to_read=[text("a")])
    assert kinds(find_problems([pale], "gave_up")) == ["gave_up", "hard_to_read"]


@pytest.mark.parametrize("outcome", ["completed", "model_error", "model_stop", "stopped"])
def test_other_endings_are_not_giving_up(outcome):
    assert find_problems([step(1, changed=True)], outcome) == []
