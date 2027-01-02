from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from playwright.sync_api import Error

from stuckpoint.actions import Action
from stuckpoint import browser
from stuckpoint.browser import SIZES, DownloadError, Size, get_browser, open_browser

ROWS = {
    "dead": 35, "live": 85, "external": 135, "popup": 185, "external-popup": 235,
    "alert": 285, "redirect": 335, "field": 385, "colour": 435, "card": 585, "pick": 635,
}


def click(name):
    return Action("click", "", 100, round(ROWS[name] / 700 * 1000))


@pytest.fixture
def driver(open_driver, site, other_site):
    site.redirect_to = other_site.url + "/thanks.html"
    return open_driver(f"{site.url}/actions.html?other={other_site.url}")


def test_screenshot_is_a_png_of_the_viewport(driver):
    png = driver.screenshot()
    assert png.startswith(b"\x89PNG")
    assert int.from_bytes(png[16:20]) == 1000 and int.from_bytes(png[20:24]) == 700


def test_dead_button_changes_nothing_despite_its_focus_style(driver):
    r = driver.perform(click("dead"))
    assert r.changed is False
    assert r.target.label == "Etkisiz" and r.target.interactive


def test_a_button_that_marks_itself_as_picked_has_answered(driver):
    assert driver.perform(click("pick")).changed is True
    assert driver.perform(click("pick")).changed is False


def test_hover_style_is_not_a_change(driver):
    assert driver.perform(click("card")).changed is False


def test_text_change_is_seen(driver):
    assert driver.perform(click("live")).changed is True


def test_colour_only_change_is_seen(driver):
    assert driver.perform(click("colour")).changed is True


def test_same_element_has_the_same_target_key(driver):
    a = driver.perform(click("dead"))
    b = driver.perform(Action("click", "", 150, 52))
    c = driver.perform(click("live"))
    assert a.target.key == b.target.key != c.target.key


def test_click_on_empty_space_is_not_interactive(driver):
    r = driver.perform(Action("click", "", 900, 900))
    assert r.changed is False and r.target.interactive is False


def test_click_just_beside_a_control_names_that_control(driver):
    r = driver.perform(Action("click", "", 270, 50))  # 20 pixels right of "Etkisiz"
    assert r.target.interactive is False and r.target.beside == "Etkisiz"
    assert driver.perform(Action("click", "", 900, 900)).target.beside == ""
    assert driver.perform(click("dead")).target.beside == ""


def test_browser_opens_even_without_the_full_build():
    calls = []

    class Chromium:
        def launch(self, **options):
            calls.append(options)
            if options:
                raise Error("Chromium distribution 'chromium' is not found")
            return "plain"

    class Playwright:
        chromium = Chromium()

    assert open_browser(Playwright()) == "plain" and calls == [{"channel": "chromium"}, {}]


def test_typing_replaces_the_old_value(driver):
    r = driver.perform(Action("type", "", 100, 550, "Deneme Kisi"))
    assert r.changed and r.target.editable
    assert driver.page.input_value("#field") == "Deneme Kisi"


def test_typing_into_a_button_does_not_press_keys(driver):
    r = driver.perform(Action("type", "", 100, round(85 / 7 * 10), "a b"))
    assert driver.page.inner_text("#out") == "Tıklama 1"  # only the click itself
    assert r.target.editable is False


def test_scroll_changes_what_is_on_screen(driver):
    assert driver.perform(Action("scroll_down", "")).changed is True
    assert driver.page.evaluate("scrollY") > 0
    driver.perform(Action("scroll_up", ""))
    assert driver.perform(Action("scroll_up", "")).changed is False


def test_link_to_another_site_is_blocked(driver, site, other_site):
    r = driver.perform(click("external"))
    assert r.blocked_url == other_site.url + "/thanks.html"
    assert driver.page.url.startswith(site.url + "/actions.html")
    assert other_site.hits == []


def test_redirect_to_another_site_returns_to_the_last_page(driver, site):
    r = driver.perform(click("redirect"))
    assert r.blocked_url
    assert driver.page.url.startswith(site.url + "/actions.html")


def test_popup_on_the_same_site_is_followed_and_back_returns(driver, site):
    assert driver.perform(click("popup")).changed is True
    assert driver.page.url == site.url + "/thanks.html"
    driver.perform(Action("back", ""))
    assert driver.page.url.startswith(site.url + "/actions.html")


def test_popup_to_another_site_is_closed(driver, site, other_site):
    r = driver.perform(click("external-popup"))
    assert r.blocked_url
    assert driver.page.url.startswith(site.url + "/actions.html")
    assert other_site.hits == []


def test_alert_counts_as_a_response_and_is_recorded(driver):
    r = driver.perform(click("alert"))
    assert r.dialogs == ["Ad gerekli"] and r.changed is True


def test_slow_answer_is_not_mistaken_for_no_answer(driver):
    driver.page.evaluate("""() => {
      document.getElementById('dead').onclick = async () => {
        await fetch('/slow'); document.getElementById('out').textContent = 'Geldi';
      };
    }""")
    assert driver.perform(click("dead")).changed is True


def test_late_redirect_to_another_site_is_never_shown(driver, site, other_site):
    driver.page.evaluate("setTimeout(() => location.href = '/redirect-external', 50)")
    driver.page.wait_for_url(other_site.url + "/**")
    driver.screenshot()
    assert driver.page.url.startswith(site.url + "/actions.html")


def test_back_on_the_first_page_stays_there(driver, site):
    r = driver.perform(Action("back", ""))
    assert r.changed is False
    assert driver.page.url.startswith(site.url + "/actions.html")


def test_visible_text_leaves_out_hidden_text(driver):
    assert "Etkisiz" in driver.visible_text()
    assert "Gizli yazı" not in driver.visible_text()


@pytest.mark.parametrize("url", ["file:///etc/hosts", "javascript:alert(1)", "örnek"])
def test_only_web_addresses_can_be_opened(open_driver, url):
    with pytest.raises(ValueError):
        open_driver(url)


FIELDS = {"name": 35, "search": 85, "city": 135, "off": 185}


def at(name, kind="click", text=""):
    return Action(kind, "", 100, round(FIELDS[name] / 700 * 1000), text)


@pytest.fixture
def form(open_driver, site):
    return open_driver(site.url + "/fields.html", {"name": "Mert Örnek"})


def test_personal_field_gets_the_fake_value_whatever_was_asked(form):
    r = form.perform(at("name", "type", "Gerçek Kişi"))
    assert form.page.input_value("#name") == r.typed == "Mert Örnek"


def test_taking_a_picture_does_not_make_fields_look_as_if_they_move(form):
    form.screenshot()
    assert form.perform(at("name", "type", "x")).changed is True
    form.screenshot()
    assert form.perform(at("search", "type", "mavi kupa")).changed is True


def test_search_field_gets_the_models_text(form):
    r = form.perform(at("search", "type", "mavi kupa"))
    assert form.page.input_value("#search") == r.typed == "mavi kupa"


def test_personal_field_without_a_fake_value_stays_empty(open_driver, site):
    d = open_driver(site.url + "/fields.html")
    r = d.perform(at("name", "type", "Gerçek Kişi"))
    assert d.page.input_value("#name") == "" and r.typed == "" and r.note


def test_clicking_a_list_reports_its_options_and_one_can_be_chosen(form):
    r = form.perform(at("city"))
    assert r.target.options == ("Seçiniz", "Ankara", "İzmir")
    r = form.perform(Action("choose", "", text="izmir"))
    assert r.changed and form.page.input_value("#city") == "35"


def test_choosing_something_not_in_the_list_does_nothing(form):
    form.perform(at("city"))
    r = form.perform(Action("choose", "", text="Paris"))
    assert not r.changed and r.note and form.page.input_value("#city") == ""


def test_choosing_needs_an_open_list(form):
    r = form.perform(Action("choose", "", text="Ankara"))
    assert not r.changed and r.note
    form.perform(at("city"))
    form.perform(at("search"))
    assert form.perform(Action("choose", "", text="Ankara")).note


def test_disabled_list_offers_nothing(form):
    assert form.perform(at("off")).target.options == ()


def test_typing_without_a_place_goes_to_the_selected_field(form):
    form.perform(at("name"))
    r = form.perform(Action("type", "", 0, 0, "Gerçek Kişi"))
    assert form.page.input_value("#name") == r.typed == "Mert Örnek"
    assert r.target.label == "Ad soyad"


def test_typing_where_there_is_no_field_says_so(form):
    r = form.perform(Action("type", "", 0, 0, "yazı"))
    assert r.typed == "" and r.note
    r = form.perform(Action("type", "", 900, 900, "yazı"))
    assert r.typed == "" and r.note


def test_typing_into_an_open_list_points_to_choosing(form):
    form.perform(at("city"))
    r = form.perform(Action("type", "", 0, 0, "Ankara"))
    assert r.typed == "" and "choose" in r.note and r.target.options
    assert form.perform(Action("choose", "", text="Ankara")).changed


@pytest.mark.parametrize("name", SIZES)
def test_clicks_land_where_the_model_points_at_every_size(open_driver, site, name):
    size = SIZES[name]
    d = open_driver(site.url + "/checkout.html", {"name": "Mert Örnek"}, size)
    png = d.screenshot()
    assert (int.from_bytes(png[16:20]), int.from_bytes(png[20:24])) == (size.width, size.height)
    box = d.page.locator("#name").bounding_box()
    width, height = d.page.evaluate("[visualViewport.width, visualViewport.height]")
    assert (width > size.width) is (name in ("tablet", "phone"))  # the page has no phone layout
    x = round((box["x"] + box["width"] / 2) / width * 1000)
    y = round((box["y"] + box["height"] / 2) / height * 1000)
    assert d.perform(Action("type", "", x, y, "a")).target.label == "Ad soyad"
    assert d.page.input_value("#name") == "Mert Örnek"


def test_phone_is_a_phone(open_driver, site):
    d = open_driver(site.url + "/thanks.html", size=SIZES["phone"])
    assert d.page.evaluate("navigator.maxTouchPoints") > 0
    assert d.page.evaluate("matchMedia('(max-width: 400px)').matches")


BUSY = {"dead": 85, "live": 135, "other": 235}


@pytest.fixture
def busy(open_driver, site):
    d = open_driver(site.url + "/busy.html")

    def do(kind, name=None):
        d.screenshot()
        d.page.wait_for_timeout(200)  # the model thinks while the page moves
        return d.perform(Action(kind, "", 100, round(BUSY[name] / 0.7)) if name else Action(kind, ""))

    do.driver = d
    return do


def test_dead_button_is_seen_on_a_page_that_moves_by_itself(busy):
    assert [busy("click", "dead").changed for _ in range(2)] == [False, False]
    assert busy("click", "live").changed is True


def test_same_action_with_the_same_end_is_a_repeat(busy):
    assert [busy("click", "dead").repeat for _ in range(3)] == [False, True, True]


def test_pressing_the_same_button_with_a_new_result_is_not_a_repeat(busy):
    assert [busy("click", "live").repeat for _ in range(3)] == [False] * 3


def test_scrolling_on_is_not_a_repeat_until_the_end_is_reached(busy):
    assert [busy("scroll_down").repeat for _ in range(5)] == [False, False, False, False, True]


def test_going_back_and_forth_is_a_repeat(busy):
    seen = [busy("click", "other").repeat, busy("back").repeat, busy("click", "other").repeat, busy("back").repeat]
    assert seen == [False, False, True, True]


def test_back_with_nowhere_to_go_is_a_repeat(busy):
    assert [busy("back").repeat for _ in range(3)] == [False, True, True]


def test_result_says_whether_the_named_control_was_hit(driver):
    def press(thought, row):
        return driver.perform(Action("click", thought, 100, round(row / 0.7)))

    hit = press("'Etkisiz' düğmesine basıyorum", 35)
    assert (hit.intent, hit.wanted) == ("match", "Etkisiz")
    other = press("'Etkili' düğmesine basıyorum", 35)
    assert (other.intent, other.wanted) == ("miss", "Etkili")
    far = driver.perform(Action("click", "'Etkili' düğmesine basıyorum", 900, 900))
    assert (far.intent, far.wanted) == ("miss", "Etkili")
    assert press("Basıyorum", 35).intent == "unsure"
    assert driver.page.inner_text("#out") == ""  # the click is never moved to the named control


def test_a_control_named_by_its_visible_text_was_hit(open_driver, site):
    page = open_driver(site.url + "/copy.html")
    copy = page.perform(Action("click", "I see the email address. I will click Copy.", 100, 50))
    assert (copy.intent, copy.wanted) == ("match", "Copy email address")
    email = page.perform(Action("click", "I will click Email.", 100, 50))
    assert (email.intent, email.wanted) == ("miss", "Email")


def test_errors_of_the_page_are_kept_with_the_step_they_belong_to(open_driver, site):
    d = open_driver(site.url + "/errors.html")
    d.screenshot()
    broken = d.perform(Action("click", "", 150, 50))
    assert [(e.acted, "404" in e.text) for e in broken.errors] == [(False, True), (True, False)]
    assert "missing.png" in broken.errors[0].text and "nothing is not defined" in broken.errors[1].text
    assert d.perform(Action("click", "", 150, 121)).errors == ()  # a console message is no error


@pytest.fixture
def press(open_driver, site, monkeypatch):
    """Press the button in the middle of a long page, with an answer written for the test."""
    monkeypatch.setattr("stuckpoint.browser.RESPONSE_WAIT", 0.4)
    driver = open_driver(site.url + "/unseen.html")

    def _press(answer, before=""):
        driver.page.evaluate("""([answer, before]) => {
          const $ = id => document.getElementById(id);
          document.getElementById('press').scrollIntoView({block: 'center'});
          document.getElementById('press').onclick = event => eval(answer);
          eval(before);
        }""", [answer, before])
        driver.screenshot()
        box = driver.page.locator("#press").bounding_box()
        return driver.perform(Action("click", "", round(box["x"] + 100), round((box["y"] + 20) / 0.7)))
    return _press


@pytest.mark.parametrize("answer, text", [
    ("$('below').textContent = 'Fiyat: 600 TL'", "Fiyat: 600 TL"),
    ("$('cart').textContent = 'Sepet: 1'", "Sepet: 1"),
    ("$('main').insertAdjacentHTML('afterbegin', '<p>Önce adını yaz.</p>')", "Önce adını yaz."),  # moves every path
    ("location.hash = 'x'; $('below').textContent = 'Fiyat'", "Fiyat"),
])
def test_an_answer_outside_the_window_is_kept(press, answer, text):
    r = press(answer)
    assert r.changed and r.unseen == (text,)


@pytest.mark.parametrize("answer", [
    "$('below').textContent = 'Fiyat'; $('beside').textContent = 'Aşağıya bak'",
    "$('below').textContent = 'Fiyat'; $('beside').style.color = 'red'",
    "$('below').textContent = 'Fiyat'; $('below').scrollIntoView()",
    "$('below').textContent = 'Fiyat'; alert('Bitti')",
    "$('below').innerHTML = '<span style=\"position:absolute;left:-9999px\">Okuyucuya</span>'",  # nobody can scroll there
    "$('below').style.height = '50px'",  # no text
    "",
])
def test_an_answer_that_can_be_seen_or_says_nothing_is_not(press, answer):
    assert press(answer).unseen == ()


def test_a_clock_outside_the_window_is_no_answer(press):
    r = press("", "setInterval(() => { $('below').textContent = performance.now(); }, 20)")
    assert r.unseen == () and r.changed is False


def test_a_moving_part_in_the_window_does_not_hide_an_unseen_answer(press):
    r = press("$('cart').textContent = 'Sepet: 1'", "setInterval(() => { $('beside').textContent = performance.now(); }, 20)")
    assert r.unseen == ("Sepet: 1",)


def test_the_controls_on_screen_are_named_once_and_only_if_they_can_be_used(driver):
    driver.page.evaluate("""() => {
      document.getElementById('dead').disabled = true;
      document.getElementById('pick').textContent = 'Etkili';
      document.getElementById('field').setAttribute('aria-label', 'Alan');
      document.body.insertAdjacentHTML('beforeend', '<button class="at" style="top:2000px">Aşağıda</button>'
        + '<div class="at" style="top:270px;background:#fff">Örtü</div>');
    }""")
    names = driver.controls()
    assert {"Etkili", "Dış site", "Alan"} <= set(names) and names.count("Etkili") == 1
    assert not {"Etkisiz", "Aşağıda", "Uyarı"} & set(names)


@pytest.mark.parametrize("problem, downloads", [
    (None, 0), ("Executable doesn't exist at /x", 1), ("Host system is missing dependencies", 0),
])
def test_the_browser_is_downloaded_only_when_it_is_missing(monkeypatch, problem, downloads):
    commands = []

    def launch(playwright):
        if problem:
            raise Error(problem)
        return SimpleNamespace(close=lambda: None)

    def run(command, **_):
        commands.append(command)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(browser, "sync_playwright", nullcontext)  # another test may have one open
    monkeypatch.setattr(browser, "open_browser", launch)
    monkeypatch.setattr(browser.subprocess, "run", run)
    get_browser()
    assert [c[1:] for c in commands] == [["-m", "playwright", "install", "chromium"]] * downloads


def test_a_failed_download_is_explained(monkeypatch):
    def launch(playwright):
        raise Error("Executable doesn't exist at /x")

    monkeypatch.setattr(browser, "sync_playwright", nullcontext)  # another test may have one open
    monkeypatch.setattr(browser, "open_browser", launch)
    monkeypatch.setattr(browser.subprocess, "run", lambda *_, **__: SimpleNamespace(returncode=1))
    with pytest.raises(DownloadError, match="internet"):
        get_browser()
