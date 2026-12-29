"""The benchmark sites do what the benchmark says they do."""
from concurrent.futures import ThreadPoolExecutor

import pytest

import benchmark.gemini
import benchmark.run
from benchmark.gemini import plan
from benchmark.run import jobs
from benchmark.sites import ALL, FIRST_ROUND, SITES, VERSIONS, SiteServer
from stuckpoint.actions import Action
from stuckpoint.browser import SIZES, BrowserDriver
from stuckpoint.measure import SuccessSign
from stuckpoint.model import QuotaReached
from stuckpoint.personas import MERT, NERMIN
from stuckpoint.usage import Usage

SITE = {s.name: s for s in ALL}
SHOP, EVENT, APPOINTMENT = FIRST_ROUND
DETAILS = [("type", "Full name"), ("type", "Phone")]
PATHS = {
    ("shop", "clean"): [("click", "Buy", 1), ("type", "Full name"), ("type", "Address"),
                        ("click", "I accept the terms of sale"), ("click", "Place order")],
    ("event", "clean"): [("type", "Full name"), ("type", "Email"), ("type", "Registration code"), ("click", "Register")],
    ("appointment", "clean"): [("click", "Dental check-up"), ("click", "Tuesday 10:00"), *DETAILS, ("click", "Confirm appointment")],
    ("appointment", "faulty"): [
        ("click", "Continue"), ("click", "Continue"), ("click", "From a friend"), ("click", "Continue"),
        ("click", "Dental check-up"), ("click", "Continue"), ("click", "Tuesday 10:00"), ("click", "Continue"),
        *DETAILS, ("click", "Continue"), ("click", "Continue"), ("click", "Confirm appointment")],
}
PATHS |= {
    ("library", "clean"): [("click", "Reserve", 1), ("type", "Full name"), ("type", "Pick-up day", 0, "12.03"),
                           ("click", "Complete reservation")],
    ("return", "clean"): [("click", "Return", 1), ("click", "Confirm return")],
    ("course", "clean"): [("click", "Show free places"), ("type", "Full name"), ("click", "Join the course")],
    ("course", "faulty"): [("click", "go straight to the sign-up form"), ("type", "Full name"), ("click", "Join the course")],
    ("museum", "clean"): [("click", "Buy tickets"), ("click", "Student, €6"), ("click", "Get ticket")],
    ("museum", "faulty"): [("click", "Corporate"), ("click", "Student, €6"), ("click", "Get ticket")],
    ("restaurant", "clean"): [("scroll_down",), ("click", "19:00"), ("click", "Book table"), ("click", "19:30"),
                              ("click", "Book table")],
    ("parking", "clean"): [("type", "Full name"), ("type", "Number plate", 0, "34ABC123"), ("click", "Get permit")],
    ("bike", "clean"): [("type", "Full name"), ("click", "Price of a full service"), ("click", "Confirm service")],
    ("bike", "faulty"): [("type", "Full name"), ("click", "Price of a full service"), ("scroll_down",), ("click", "Confirm service")],
    ("gym", "clean"): [("click", "freeze your membership"), ("click", "1 month"), ("click", "Confirm")],
}
for _name in ("shop", "event", "library", "return", "restaurant", "parking", "gym"):
    PATHS[_name, "faulty"] = PATHS[_name, "clean"]


@pytest.fixture(autouse=True)
def quick_pages(monkeypatch):
    monkeypatch.setattr("stuckpoint.browser.RESPONSE_WAIT", 0.4)


@pytest.fixture
def visit(chromium):
    """Open a site the way a persona gets it: through the tool, by pointing at the picture."""
    drivers = []
    with SiteServer() as server:
        def _open(site, version, mouse=True):
            driver = BrowserDriver(chromium, server.url(site, version), NERMIN.identity, SIZES["laptop"], mouse)
            drivers.append(driver)
            return driver
        yield _open
        for d in drivers:
            d.close()


def do(driver, kind, label="", nth=0, text="4718"):
    if not label:
        return driver.perform(Action(kind, ""))
    control = driver.page.get_by_role("button", name=label, exact=True).or_(
        driver.page.get_by_role("link", name=label, exact=True)).or_(
        driver.page.get_by_label(label, exact=True)).nth(nth)
    box = control.bounding_box()
    assert box and box["y"] + box["height"] <= 800, f"{label} is not visible without scrolling"
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    return driver.perform(Action(kind, "", round(x / 1.28), round(y / 0.8), text))


def finished(site, driver):
    return SuccessSign(site.sign).present(driver.page.url, driver.visible_text())


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("site", ALL, ids=lambda s: s.name)
def test_site_can_be_completed(visit, site, version):
    driver = visit(site, version)
    path = PATHS[site.name, version]
    for step in path:
        assert not finished(site, driver)
        assert do(driver, *step).changed
    assert finished(site, driver)
    assert len(path) <= NERMIN.step_limit
    if version == "clean":
        assert len(path) <= MERT.step_limit / 2


@pytest.mark.parametrize("site", [s for s in ALL if not s.held_out], ids=lambda s: s.name)
def test_nothing_on_the_clean_sites_is_out_of_reach_without_a_mouse(visit, site):
    driver = visit(site, "clean", mouse=False)
    for step in PATHS[site.name, "clean"]:
        result = do(driver, *step)
        assert result.changed and result.reach in ("", "reached")
    assert finished(site, driver)


def test_long_path_is_longer_than_mert_has_steps():
    assert len(PATHS["appointment", "faulty"]) == 13 > MERT.step_limit


def test_only_the_faulty_shop_stays_silent_about_what_is_missing(visit):
    for version, answers in (("clean", True), ("faulty", False)):
        driver = visit(SHOP, version)
        do(driver, "click", "Buy", 1)
        assert do(driver, "click", "Place order").changed is answers
        assert ("Missing: full name" in driver.visible_text()) is answers


def test_event_code_differs_only_in_how_it_looks(visit):
    looks = {}
    for version in VERSIONS:
        code = visit(EVENT, version).page.locator("#code")
        assert code.inner_text() == "Registration code: 4718"
        looks[version] = code.evaluate("e => [getComputedStyle(e).fontSize, getComputedStyle(e).color]")
    assert looks == {"clean": ["18px", "rgb(34, 34, 34)"], "faulty": ["11px", "rgb(185, 185, 185)"]}


@pytest.mark.parametrize("version", VERSIONS)
def test_wrong_code_is_explained_in_both_versions(visit, version):
    driver = visit(EVENT, version)
    driver.page.fill("#name", "a"), driver.page.fill("#email", "b"), driver.page.fill("#signup-code", "1234")
    assert do(driver, "click", "Register").changed
    assert "The code is in the event details" in driver.visible_text()


def test_the_message_about_the_day_helps_only_in_the_clean_library(visit):
    for version, text in (("clean", "Write the day like 12.03"), ("faulty", "Invalid value.")):
        driver = visit(SITE["library"], version)
        for step in [("click", "Reserve", 1), ("type", "Full name"), ("type", "Pick-up day", 0, "12 March"),
                     ("click", "Complete reservation")]:
            do(driver, *step)
        assert text in driver.visible_text() and not finished(SITE["library"], driver)


def test_the_faulty_course_button_does_nothing_that_can_be_seen(visit):
    for version, answers in (("clean", True), ("faulty", False)):
        assert do(visit(SITE["course"], version), "click", "Show free places").changed is answers


def test_the_faulty_restaurant_answers_out_of_sight(visit):
    for version, in_sight in (("clean", True), ("faulty", False)):
        driver = visit(SITE["restaurant"], version)
        for step in [("scroll_down",), ("click", "19:00"), ("click", "Book table")]:
            result = do(driver, *step)
        assert bool(result.unseen) is not in_sight
        box = driver.page.get_by_text("19:00 has just been taken").bounding_box()
        assert (0 <= box["y"] <= 780) is in_sight


def test_the_faulty_bike_shop_shows_the_price_below_the_window(visit):
    for version, in_sight in (("clean", True), ("faulty", False)):
        driver = visit(SITE["bike"], version)
        do(driver, "type", "Full name")
        do(driver, "click", "Price of a full service")
        box = driver.page.get_by_text("Full service: €60").bounding_box()
        assert (box["y"] + box["height"] <= 800) is in_sight and box["y"] > 0


def test_the_way_to_freeze_looks_like_plain_words_only_in_the_faulty_gym(visit):
    looks = {}
    for version in VERSIONS:
        page = visit(SITE["gym"], version).page
        look = "e => [getComputedStyle(e).color, getComputedStyle(e).textDecorationLine]"
        looks[version] = page.locator("#freeze").evaluate(look) == page.locator("#main").evaluate(look)
    assert looks == {"clean": False, "faulty": True}


@pytest.mark.parametrize("version", VERSIONS)
def test_a_plate_with_spaces_is_refused_in_both_versions(visit, version):
    driver = visit(SITE["parking"], version)
    for step in [("type", "Full name"), ("type", "Number plate", 0, "34 ABC 123"), ("click", "Get permit")]:
        do(driver, *step)
    assert "does not follow the rule" in driver.visible_text()


def test_wrong_product_or_time_does_not_count_as_done(visit):
    driver = visit(APPOINTMENT, "clean")
    for step in [("click", "Filling"), ("click", "Tuesday 10:00"), *DETAILS, ("click", "Confirm appointment")]:
        do(driver, *step)
    assert not finished(APPOINTMENT, driver)


def test_the_broken_course_button_is_measured_with_its_errors(visit):
    result = do(visit(SITE["course"], "faulty"), "click", "Show free places")
    assert [e.acted for e in result.errors] == [True, True]
    assert "404" in result.errors[0].text and "free-seats.json" in result.errors[0].text
    assert "code stopped" in result.errors[1].text
    assert do(visit(SITE["course"], "clean"), "click", "Show free places").errors == ()


@pytest.mark.parametrize("version, texts", [("clean", []), ("faulty", ["Registration code: 4718"])])
def test_the_pale_code_is_measured(visit, version, texts):
    assert [t["text"] for t in visit(EVENT, version).check_text()["hard"]] == texts


def test_versions_differ_in_one_file_only():
    for site in ALL:
        names = {v: sorted(f.name for f in (SITES / site.name / v).iterdir()) for v in VERSIONS}
        assert names["clean"] == names["faulty"] and len(names["clean"]) == 1


class GivesUp:
    def __init__(self):
        self.calls = 0

    def ask(self, *args):
        self.calls += 1
        return '{"thought": "", "action": "give_up"}'


def test_there_are_132_jobs():
    assert len({(s.name, v, p.name, n) for s, v, p, n in jobs()}) == 132


def test_the_two_newest_sites_are_held_out():
    assert [s.name for s in ALL if s.held_out] == ["bike", "gym"]


def test_a_stopped_round_carries_on_and_refuses_changed_code(tmp_path, monkeypatch):
    client, todo = GivesUp(), jobs()[:2]

    def run_all(*args):  # in its own thread, because the tests already have a browser in this one
        with ThreadPoolExecutor(1) as pool:
            pool.submit(benchmark.run.run_all, *args).result()

    run_all(tmp_path, client, todo[:1])
    calls = client.calls
    run_all(tmp_path, client, todo)
    assert client.calls == 2 * calls  # the first job was not repeated
    assert len(list(tmp_path.glob("*/finished.json"))) == 2
    monkeypatch.setattr("benchmark.run.fingerprint", lambda: "other")
    with pytest.raises(SystemExit):
        run_all(tmp_path, client, todo)


def test_a_round_stopped_by_the_limit_repeats_only_the_unfinished_run(tmp_path):
    class Runs(GivesUp):
        full = True

        def ask(self, *args):
            if self.full and self.calls >= 2:
                raise QuotaReached("daily limit")
            return super().ask(*args)

    client, todo = Runs(), jobs(1)[:2]

    def go():
        with ThreadPoolExecutor(1) as pool:
            pool.submit(benchmark.run.run_all, tmp_path, client, todo).result()

    with pytest.raises(SystemExit, match="limit"):
        go()
    assert len(list(tmp_path.glob("*/finished.json"))) == 1
    client.full = False
    go()
    assert len(list(tmp_path.glob("*/finished.json"))) == 2 and client.calls == 4


def test_gemini_plan_counts_requests_and_sends_none(tmp_path, monkeypatch, capsys):
    p = plan(tmp_path, Usage(tmp_path / "usage.json"))
    assert p["left"] == 44 and p["most_requests"] == 22 * (21 + 11) == 704
    assert 0 < p["likely_requests"] < p["left_today"] == 500
    monkeypatch.setattr("sys.argv", ["gemini"])
    monkeypatch.setattr("benchmark.gemini.run_all", lambda *_: pytest.fail("nothing may be sent"))
    benchmark.gemini.main()
    assert "Nothing was sent" in capsys.readouterr().out
