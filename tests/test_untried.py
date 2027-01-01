"""The list of controls that no persona used."""
import pytest

from stuckpoint.actions import Action
from stuckpoint.untried import untried


@pytest.fixture(autouse=True)
def quick_pages(monkeypatch):
    monkeypatch.setattr("stuckpoint.browser.RESPONSE_WAIT", 0.3)


def click(driver, y, kind="click", text="", x=100):
    """At a spot in pixels of the 1000 by 700 window."""
    driver.perform(Action(kind, "", x, round(y / 0.7), text))


def left(*drivers):
    for d in drivers:
        d.screenshot()
    return {(c["kind"], c["name"]): c for c in untried([{"controls": d.coverage.saved()} for d in drivers])["controls"]}


@pytest.fixture
def driver(open_driver, site):
    return open_driver(site.url + "/controls.html")


def test_everything_a_person_could_use_is_listed_and_nothing_hidden(driver):
    found = left(driver)
    assert set(found) == {
        ("button", "Cart (0)"), ("button", "Choose"), ("field", "Terms"), ("link", "Second page"), ("link", "Partner"),
        ("button", "Pay"), ("button", "Card"), ("field", "Colour"), ("field", "Name"), ("frame", "Map"), ("button", ""),
        ("button", "In a component"), ("button", "19:00"), ("button", "20:00"), ("button", "Far down"),
    }
    assert found["button", "Choose"]["count"] == 2
    assert [name for (_, name), c in found.items() if not c["in_sight"]] == ["Far down"]
    assert [name for (_, name), c in found.items() if c["off"]] == ["Pay"]
    assert [name for (_, name), c in found.items() if c["away"]] == ["Partner"]


@pytest.mark.parametrize("y, gone", [
    (185, ("field", "Terms")), (385, ("button", "Card")), (435, ("field", "Colour")), (485, ("field", "Name")),
    (535, ("frame", "Map")), (585, ("button", "")), (610, ("button", "In a component")),
])
def test_a_control_that_was_pressed_is_not_listed(driver, y, gone):
    click(driver, y)
    found = left(driver)
    assert gone not in found and len(found) == 14


def test_typing_into_a_field_uses_it(driver):
    click(driver, 485, "type", "Ada")
    assert ("field", "Name") not in left(driver)


def test_one_of_two_with_the_same_name_is_still_open(driver):
    click(driver, 85)
    assert (left(driver)["button", "Choose"]["used"], left(driver)["button", "Choose"]["count"]) == (1, 2)
    click(driver, 85)
    assert left(driver)["button", "Choose"]["used"] == 1
    click(driver, 135)
    assert ("button", "Choose") not in left(driver)


def test_a_button_that_only_counts_up_stays_the_same_button(driver):
    click(driver, 35)
    assert not [name for _, name in left(driver) if name.startswith("Cart")]


def test_buttons_that_differ_in_a_number_are_different_when_they_stand_together(driver):
    click(driver, 665)
    found = left(driver)
    assert ("button", "19:00") not in found and ("button", "20:00") in found


def test_a_link_counts_once_on_all_pages_and_a_button_on_each(driver):
    click(driver, 235)
    assert driver.page.url.endswith("?second")
    driver.screenshot()
    listed = untried([{"controls": driver.coverage.saved()}])["controls"]
    assert not [c for c in listed if c["name"] == "Second page"]
    assert [c["page"] for c in listed if c["name"] == "Partner"] == ["/controls.html"]
    assert [c["page"] for c in listed if c["name"] == "Far down"] == ["/controls.html", "/controls.html?second"]


def test_what_one_persona_used_is_not_open_for_the_others(open_driver, site):
    a, b = (open_driver(site.url + "/controls.html") for _ in range(2))
    click(a, 85)
    click(b, 135)
    click(b, 385)
    found = left(a, b)
    assert ("button", "Choose") not in found and ("button", "Card") not in found and ("field", "Terms") in found


def test_a_control_the_keyboard_never_reached_was_not_used(open_driver, site):
    driver = open_driver(site.url + "/controls.html", mouse=False)
    click(driver, 385)  # only a mouse can press the card
    click(driver, 85)
    found = left(driver)
    assert ("button", "Card") in found and found["button", "Choose"]["used"] == 1


def test_older_runs_have_no_list():
    assert untried([{"steps": []}]) is None and untried([]) is None
