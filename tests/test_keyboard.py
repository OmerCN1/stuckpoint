"""The persona without a mouse gets only as far as real key presses take it."""
import json

import pytest

from stuckpoint.actions import Action
from stuckpoint.browser import Size
from stuckpoint.measure import SuccessSign
from stuckpoint.personas import DENIZ, MERT, build_prompt
from stuckpoint.session import run_persona, run_session

HEIGHT = 700


@pytest.fixture(autouse=True)
def quick_pages(monkeypatch):
    monkeypatch.setattr("stuckpoint.browser.RESPONSE_WAIT", 0.4)


@pytest.fixture
def driver(open_driver, site):
    return open_driver(site.url + "/keyboard.html", mouse=False)


def at(y, x=100, kind="click", text=""):
    return Action(kind, "", x, round(y / HEIGHT * 1000), text)


def said(driver):
    return driver.page.inner_text("#said")


def test_a_real_button_is_reached_and_pressed_without_the_pointer(driver):
    r = driver.perform(at(65))
    assert (r.reach, r.tabs, r.changed, said(driver)) == ("reached", 2, True, "real")
    assert r.target.label == "Real button" and driver.page.evaluate("pointer") == 0


def test_a_control_that_tab_skips_is_not_pressed(driver):
    r = driver.perform(at(105))
    assert r.reach == "unreachable" and r.tabs > 10 and r.target.label == "Fake button"
    assert not r.changed and said(driver) == "nothing" and "Tab" in r.note
    assert driver.page.evaluate("scrollY") == 0  # the walk ended back where the persona was looking


def test_something_that_only_looks_clickable_is_less_certain(driver):
    assert driver.perform(at(145)).reach == "perhaps_unreachable"


def test_space_is_tried_when_enter_does_nothing(driver):
    r = driver.perform(at(185))
    assert r.reach == "reached" and r.changed and said(driver) == "space"


def test_a_control_that_ignores_the_keyboard_did_nothing(driver):
    r = driver.perform(at(225))
    assert r.reach == "reached" and not r.changed and said(driver) == "nothing"


def test_a_checkbox_is_ticked_through_its_label(driver):
    assert driver.perform(at(265, x=120)).changed
    assert driver.page.is_checked("#terms")


def test_a_label_does_not_make_a_hidden_field_reachable(driver):
    r = driver.perform(at(300, x=80))
    assert r.reach == "unreachable" and r.target.label == "Upload"


@pytest.mark.parametrize("selector, done", [
    ("#large", "document.querySelector('[value=l]').checked"),
    ("#tab2", "document.getElementById('said').textContent === 'tab two'"),
])
def test_arrow_keys_move_inside_a_group(driver, selector, done):
    box = driver.page.locator(selector).bounding_box()
    r = driver.perform(at(box["y"] + 5, x=round(box["x"] + box["width"] / 2)))
    assert r.reach == "reached" and r.changed and driver.page.evaluate(done)


def test_a_disabled_button_is_not_called_unreachable(driver):
    r = driver.perform(at(425))
    assert r.reach == "off" and not r.changed


def test_a_second_link_to_the_same_place_is_enough(driver):
    r = driver.perform(at(455, x=70))
    assert r.reach == "reached" and driver.page.url.endswith("#same")


def test_a_box_with_one_link_is_used_through_that_link(driver):
    r = driver.perform(at(625, x=250))
    assert r.reach == "reached" and driver.page.url.endswith("#card")


def test_text_is_nothing_to_press(driver):
    r = driver.perform(at(580, x=70))
    assert (r.reach, r.tabs, r.changed) == ("nothing", 0, False)


def test_a_field_and_a_list_can_be_filled(driver):
    r = driver.perform(at(540, x=150, kind="type", text="abc"))
    assert r.typed == "abc" and driver.page.input_value("#colour") == "abc"
    r = driver.perform(at(500, x=130))
    assert r.target.options == ("Ankara", "Izmir")
    driver.perform(Action("choose", "", text="Izmir"))
    assert driver.page.input_value("#city") == "Izmir"


def test_controls_inside_a_frame(driver):
    assert driver.perform(at(75, x=560)).reach == "reached"
    assert driver.page.frames[1].inner_text("button") == "Pressed inside"
    assert driver.perform(at(125, x=560)).reach == "unreachable"


def test_the_page_scrolls_with_the_keyboard_even_after_a_list(driver):
    driver.perform(at(500, x=130))
    assert driver.perform(Action("scroll_down", "")).changed
    assert driver.page.evaluate("scrollY") > 300 and driver.page.input_value("#city") == "Ankara"
    driver.perform(Action("scroll_up", ""))
    assert driver.page.evaluate("[scrollY, pointer]") == [0, 0]


def test_a_keyboard_trap_ends_the_walk(driver):
    driver.page.evaluate("""document.querySelector('button').addEventListener('keydown', e => {
      if (e.key === 'Tab') e.preventDefault(); })""")
    r = driver.perform(at(225))
    assert r.reach == "unreachable" and r.tabs < 20


def test_suggestions_that_close_on_tab_are_not_called_unreachable(driver):
    driver.page.evaluate("""() => {
      const list = document.createElement('div');
      list.innerHTML = '<span role=option style="position:absolute;left:500px;top:300px;width:200px;height:30px">Suggested</span>';
      document.body.append(list);
      const name = document.getElementById('colour');
      name.focus(); name.addEventListener('blur', () => list.remove());
    }""")
    assert driver.perform(at(315, x=550)).reach == "gone"


def test_suggestions_named_by_the_field_are_reached_with_the_arrows(driver):
    driver.page.evaluate("""() => {
      document.body.insertAdjacentHTML('beforeend', '<div id=list role=listbox>' + ['a', 'b'].map((t, i) =>
        `<div role=option id=o${i} style="position:absolute;left:500px;top:${300 + 40 * i}px;width:200px;height:30px">${t}</div>`).join('') + '</div>');
      const name = document.getElementById('colour');
      let now = -1;
      name.setAttribute('aria-controls', 'list'); name.focus();
      name.addEventListener('keydown', e => {
        if (e.key === 'ArrowDown') name.setAttribute('aria-activedescendant', 'o' + (now = (now + 1) % 2));
      });
    }""")
    r = driver.perform(at(355, x=550))
    assert (r.reach, r.tabs) == ("reached", 0)


def session(open_driver, site, tmp_path, *replies, mouse=False):
    replies = iter(replies)
    driver = open_driver(site.url + "/keyboard.html", mouse=mouse)
    return run_session(driver, lambda *_: next(replies), SuccessSign("never"), 20, tmp_path)


def reply(y, thought="", action="click", x=100):
    return json.dumps({"thought": thought, "action": action, "x": x, "y": round(y / HEIGHT * 1000), "text": ""})


GIVE_UP = reply(0, action="give_up")


def test_one_try_is_a_measured_finding_and_takes_in_the_ending(open_driver, site, tmp_path):
    r = session(open_driver, site, tmp_path, reply(105), reply(105), reply(105), GIVE_UP)
    (f,) = r.findings
    assert (f.kind, f.label, f.place, f.step) == ("out_of_reach", "Measured", "Fake button", 1)
    assert "3 times. The persona gave up." in f.message and not f.persona_mistake


def test_a_box_that_may_not_be_a_control_is_unclear(open_driver, site, tmp_path):
    r = session(open_driver, site, tmp_path, reply(145), GIVE_UP)
    assert [(f.kind, f.label) for f in r.findings] == [("out_of_reach", "Unclear")]


def test_a_dead_control_says_that_only_the_keyboard_was_tried(open_driver, site, tmp_path):
    press = reply(225, "I press “Mouse only”.")
    r = session(open_driver, site, tmp_path, press, press, press, GIVE_UP)
    (f,) = r.findings
    assert (f.kind, f.label) == ("repeated_click", "Measured") and "a mouse was not tried" in f.message


def test_with_a_mouse_nothing_is_out_of_reach(open_driver, site, tmp_path):
    r = session(open_driver, site, tmp_path, reply(105), GIVE_UP, mouse=True)
    assert [f.kind for f in r.findings] == ["gave_up"] and r.steps[0].result.reach == ""


def test_deniz_gets_no_mouse_and_is_told_so(chromium, site, tmp_path):
    class Client:
        prompts = []

        def ask(self, system, user, picture, schema=None):
            self.prompts.append((system, user))
            y = round(105 / 800 * 1000)  # Deniz has the laptop screen
            return [json.dumps({"thought": "", "action": "click", "x": 80, "y": y}), GIVE_UP, "{}"][len(self.prompts) - 1]

    client = Client()
    r = run_persona(chromium, client, DENIZ, site.url + "/keyboard.html", "task", SuccessSign("never"), tmp_path,
                    size=Size(1280, 800))
    assert r.findings[0].kind == "out_of_reach"
    assert "You have no mouse" in client.prompts[0][0] and "never stopped there" in client.prompts[1][1]
    assert "cannot be reached with the keyboard" in client.prompts[2][1]
    assert "You have no mouse" not in build_prompt(MERT, "task", [])[0]
