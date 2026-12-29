import pytest

from stuckpoint.browser import Size
from stuckpoint.legibility import hard_to_read


@pytest.fixture
def texts(open_driver, site):
    return {t["text"]: t for t in hard_to_read(open_driver(site.url + "/text.html").page)}


def test_only_small_or_pale_text_that_is_on_screen_is_found(texts):
    assert set(texts) == {"Küçük yazı", "Soluk yazı", "Koyu üstünde koyu", "Saydam yazı"}


def test_size_and_contrast_are_measured(texts):
    small, pale = texts["Küçük yazı"], texts["Soluk yazı"]
    assert (small["px"], small["small"], small["pale"]) == (10, True, False)
    assert (pale["contrast"], pale["small"], pale["pale"]) == (1.9, False, True)  # 1.96, never rounded up
    assert 0 < pale["x"] < 1000 and 0 < pale["y"] < 1000


def test_a_page_shown_zoomed_out_has_smaller_text(open_driver, site):
    page = open_driver(site.url + "/text.html", size=Size(390, 844, True)).page
    assert page.evaluate("visualViewport.scale") < 1
    assert "Normal yazı" in {t["text"] for t in hard_to_read(page)}
