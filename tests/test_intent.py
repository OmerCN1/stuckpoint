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


FORM = ["Copy email address", "Email", "Send"]


@pytest.mark.parametrize(
    "thought",
    [
        "I can see the email address. I will click Copy to finish.",
        "I need the email address, so I press the 'Copy' button.",
        "I will click COPY next to the email address.",
    ],
)
def test_a_control_can_be_named_by_the_text_on_it(thought):
    """Its label for screen readers can be longer than what a person sees."""
    assert compare(thought, "Copy email address", "Copy", FORM) == ("match", "Copy email address")


@pytest.mark.parametrize(
    "thought, wanted",
    [
        ("I will click Send now.", "Send"),
        ("I want to copy the address, so I press 'Email'.", "Email"),
        ("I will click Copyright, then Send.", "Send"),
    ],
)
def test_naming_another_control_is_still_a_miss(thought, wanted):
    assert compare(thought, "Copy email address", "Copy", FORM) == ("miss", wanted)


def test_a_word_that_may_be_the_button_or_an_ordinary_verb_blames_nobody():
    thought = "I will use the copy button next to the email address."
    assert compare(thought, "Copy email address", "Copy", FORM) == ("unsure", "")
