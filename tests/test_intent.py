import pytest

from stuckpoint.intent import compare

MENU = ["Play", "About", "Projects", "Experience", "Contact", "Read more : Weather app"]


@pytest.mark.parametrize(
    "thought, wanted",
    [
        ("Ayşe'nin e-posta adresini bulmak için 'Contact' kısmına gitmem gerekiyor.", "Contact"),
        ("I will click the 'Contact' link to find Ayşe's address.", "Contact"),
        ("“Contact” bağlantısına basıyorum", "Contact"),
        ("Contact menüsüne tıklamalıyım", "Contact"),
        ("'Read more' düğmesine basacağım", "Read more : Weather app"),
    ],
)
def test_wanting_a_control_and_hitting_something_else_is_a_miss(thought, wanted):
    assert compare(thought, "", "", MENU) == ("miss", wanted)
    assert compare(thought, "Play", "", MENU) == ("miss", wanted)


@pytest.mark.parametrize(
    "thought, hit",
    [
        ("Siparişi tamamla butonuna basmalıyım", "Siparişi tamamla"),
        ("'Sipariği ver' butonu görünüyor, basıyorum", "Siparişi ver"),  # misread through the blur
        ("'Ödemeye geç' var ama önce 'Sil' düğmesine basacağım", "Sil"),
        ("SİPARİŞİ TAMAMLA düğmesine basıyorum", "Siparişi tamamla"),
    ],
)
def test_hitting_what_was_named_is_a_match(thought, hit):
    assert compare(thought, hit, "", [hit, "Ödemeye geç"])[0] == "match"


@pytest.mark.parametrize(
    "thought, hit",
    [("Buraya basıyorum", ""), ("Devam etmem gerekiyor", "Siparişi tamamla"), ("", "Contact"),
     ("'Kaydet' düğmesine basıyorum", "")],
)
def test_naming_nothing_on_the_page_is_unsure(thought, hit):
    assert compare(thought, hit, "", MENU) == ("unsure", "")


def test_text_that_was_taken_for_a_button():
    assert compare("'Yeşil defter' yazısına basıyorum", "", "Yeşil defter", MENU)[0] == "match"
    # but the control that was named comes first
    both = compare("'Yeşil defter' için 'Contact' düğmesine basıyorum", "", "Yeşil defter", MENU)
    assert both == ("miss", "Contact")


def test_text_with_the_name_of_a_field_leaves_it_open_which_was_meant():
    thought = "'Kayıt kodu' yanlış diyor, tekrar bakıyorum"
    assert compare(thought, "", "Kayıt kodu: 4718", ["Kayıt kodu", "Kaydol"]) == ("unsure", "")
