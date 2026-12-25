"""The benchmark sites do what the benchmark says they do."""
from concurrent.futures import ThreadPoolExecutor

import pytest

import benchmark.gemini
import benchmark.run
from benchmark.gemini import plan
from benchmark.run import jobs
from benchmark.sites import ALL, SITES, VERSIONS, SiteServer
from stuckpoint.actions import Action
from stuckpoint.browser import SIZES, BrowserDriver
from stuckpoint.measure import SuccessSign
from stuckpoint.model import QuotaReached
from stuckpoint.personas import MERT, NERMIN
from stuckpoint.usage import Usage

SHOP, EVENT, APPOINTMENT = ALL
DETAILS = [("type", "Ad soyad"), ("type", "Telefon")]
PATHS = {
    ("shop", "clean"): [("click", "Satın al", 1), ("type", "Ad soyad"), ("type", "Adres"),
                        ("click", "Satış sözleşmesini kabul ediyorum"), ("click", "Siparişi ver")],
    ("event", "clean"): [("type", "Ad soyad"), ("type", "E-posta"), ("type", "Kayıt kodu"), ("click", "Kaydol")],
    ("appointment", "clean"): [("click", "Diş kontrolü"), ("click", "Salı 10.00"), *DETAILS, ("click", "Randevuyu onayla")],
    ("appointment", "faulty"): [
        ("click", "Devam"), ("click", "Devam"), ("click", "Arkadaşımdan"), ("click", "Devam"),
        ("click", "Diş kontrolü"), ("click", "Devam"), ("click", "Salı 10.00"), ("click", "Devam"),
        *DETAILS, ("click", "Devam"), ("click", "Devam"), ("click", "Randevuyu onayla")],
}
PATHS["shop", "faulty"], PATHS["event", "faulty"] = PATHS["shop", "clean"], PATHS["event", "clean"]


@pytest.fixture(autouse=True)
def quick_pages(monkeypatch):
    monkeypatch.setattr("stuckpoint.browser.RESPONSE_WAIT", 0.4)


@pytest.fixture
def visit(chromium):
    """Open a site the way a persona gets it: through the tool, by pointing at the picture."""
    drivers = []
    with SiteServer() as server:
        def _open(site, version):
            driver = BrowserDriver(chromium, server.url(site, version), NERMIN.identity, SIZES["laptop"])
            drivers.append(driver)
            return driver
        yield _open
        for d in drivers:
            d.close()


def do(driver, kind, label, nth=0):
    control = driver.page.get_by_role("button", name=label, exact=True).or_(
        driver.page.get_by_label(label, exact=True)).nth(nth)
    box = control.bounding_box()
    assert box and box["y"] + box["height"] <= 800, f"{label} is not visible without scrolling"
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    return driver.perform(Action(kind, "", round(x / 1.28), round(y / 0.8), "4718"))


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


def test_long_path_is_longer_than_mert_has_steps():
    assert len(PATHS["appointment", "faulty"]) == 13 > MERT.step_limit


def test_only_the_faulty_shop_stays_silent_about_what_is_missing(visit):
    for version, answers in (("clean", True), ("faulty", False)):
        driver = visit(SHOP, version)
        do(driver, "click", "Satın al", 1)
        assert do(driver, "click", "Siparişi ver").changed is answers
        assert ("Eksik: ad soyad" in driver.visible_text()) is answers


def test_event_code_differs_only_in_how_it_looks(visit):
    looks = {}
    for version in VERSIONS:
        code = visit(EVENT, version).page.locator("#code")
        assert code.inner_text() == "Kayıt kodu: 4718"
        looks[version] = code.evaluate("e => [getComputedStyle(e).fontSize, getComputedStyle(e).color]")
    assert looks == {"clean": ["18px", "rgb(34, 34, 34)"], "faulty": ["11px", "rgb(185, 185, 185)"]}


@pytest.mark.parametrize("version", VERSIONS)
def test_wrong_code_is_explained_in_both_versions(visit, version):
    driver = visit(EVENT, version)
    driver.page.fill("#name", "a"), driver.page.fill("#email", "b"), driver.page.fill("#signup-code", "1234")
    assert do(driver, "click", "Kaydol").changed
    assert "Kod, etkinlik bilgilerinde yazıyor" in driver.visible_text()


def test_wrong_product_or_time_does_not_count_as_done(visit):
    driver = visit(APPOINTMENT, "clean")
    for step in [("click", "Dolgu"), ("click", "Salı 10.00"), *DETAILS, ("click", "Randevuyu onayla")]:
        do(driver, *step)
    assert not finished(APPOINTMENT, driver)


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


def test_there_are_36_jobs():
    assert len({(s.name, v, p.name, n) for s, v, p, n in jobs()}) == 36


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
                raise QuotaReached("günlük sınır")
            return super().ask(*args)

    client, todo = Runs(), jobs(1)[:2]

    def go():
        with ThreadPoolExecutor(1) as pool:
            pool.submit(benchmark.run.run_all, tmp_path, client, todo).result()

    with pytest.raises(SystemExit, match="sınır"):
        go()
    assert len(list(tmp_path.glob("*/finished.json"))) == 1
    client.full = False
    go()
    assert len(list(tmp_path.glob("*/finished.json"))) == 2 and client.calls == 4


def test_gemini_plan_counts_requests_and_sends_none(tmp_path, monkeypatch, capsys):
    p = plan(tmp_path, Usage(tmp_path / "usage.json"))
    assert p["left"] == 12 and p["most_requests"] == 6 * (21 + 11) == 192
    assert 0 < p["likely_requests"] < p["most_requests"] < p["left_today"] == 500
    monkeypatch.setattr("sys.argv", ["gemini"])
    monkeypatch.setattr("benchmark.gemini.run_all", lambda *_: pytest.fail("nothing may be sent"))
    benchmark.gemini.main()
    assert "Nothing was sent" in capsys.readouterr().out
