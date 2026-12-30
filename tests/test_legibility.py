import pytest

from stuckpoint.browser import Size
from stuckpoint.legibility import check_text


@pytest.fixture
def texts(open_driver, site):
    return {t["text"]: t for t in check_text(open_driver(site.url + "/text.html").page)["hard"]}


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
    assert "Normal yazı" in {t["text"] for t in check_text(page)["hard"]}


def test_text_that_is_fine_is_named_with_its_place(open_driver, site):
    fine = check_text(open_driver(site.url + "/text.html").page)["fine"]
    assert [t["text"] for t in fine] == ["Normal yazı", "Büyük gri başlık", "Koyu üstünde beyaz"]
    assert all(0 < t["x"] < 1000 and 0 < t["y"] < 1000 for t in fine)


def test_text_that_cannot_be_judged_is_named(open_driver, site):
    page = open_driver(site.url + "/text.html").page
    assert check_text(page)["doubtful"] == ["Geçişli zemin", "Kapalı düğme"]


@pytest.mark.parametrize("html, doubtful", [
    ('<input placeholder="Pale hint"><style>::placeholder { color: #ccc }</style>', ["Pale hint"]),
    ('<input value="Tiny value" style="font-size:9px">', ["Tiny value"]),
    ('<select style="color:#ccc"><option>Pale choice</select>', ["Pale choice"]),
    ('<input type="submit" value="Pale button" style="color:#ccc;background:#fff">', ["Pale button"]),
    ('<input placeholder="Clear hint"><textarea>Clear</textarea><input type="checkbox">', []),
    ('<input type="password" value="secret" style="font-size:9px">', []),
    ('<iframe srcdoc="hello"></iframe>', ["a frame"]),
    ('<iframe srcdoc="hello" style="position:absolute;top:5000px"></iframe>', []),
    ('<svg><text y="20" fill="#eee">Drawn text</text></svg>', ["Drawn text"]),
    ('<p style="opacity:.3">Faded text</p>', ["Faded text"]),
])
def test_fields_frames_and_drawings_are_doubtful_but_not_reported(open_driver, site, html, doubtful):
    page = open_driver(site.url + "/text.html").page
    page.set_content(html)
    found = check_text(page)
    assert (found["hard"], found["doubtful"]) == ([], doubtful)
    assert not {t["text"] for t in found["fine"]} & set(doubtful)
