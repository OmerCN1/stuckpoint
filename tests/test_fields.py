import pytest

from stuckpoint.fields import personal_kind


def hints(**given):
    return {"type": "text", "autocomplete": "", "label": "", "placeholder": "", "name": "", "id": "", **given}


@pytest.mark.parametrize(
    "given, kind",
    [
        ({"label": "Ad soyad"}, "name"),
        ({"label": "ADINIZ SOYADINIZ *"}, "name"),
        ({"label": "Ad"}, "first_name"),
        ({"label": "Adınız"}, "first_name"),
        ({"label": "Soyadı"}, "last_name"),
        ({"name": "firstName"}, "first_name"),
        ({"id": "last_name"}, "last_name"),
        ({"placeholder": "Full name"}, "name"),
        ({"label": "Kart üzerindeki isim"}, "name"),
        ({"type": "email"}, "email"),
        ({"label": "E-posta adresi"}, "email"),
        ({"name": "userEmail"}, "email"),
        ({"type": "tel"}, "phone"),
        ({"label": "Cep telefonu"}, "phone"),
        ({"label": "Teslimat adresi"}, "address"),
        ({"autocomplete": "shipping street-address"}, "address"),
        ({"label": "Kart numarası"}, "card"),
        ({"type": "tel", "autocomplete": "cc-number"}, "card"),
        ({"type": "tel", "name": "cardNumber"}, "card"),
        ({"label": "Son kullanma tarihi"}, "card_expiry"),
        ({"label": "CVV"}, "card_code"),
        ({"type": "password", "label": "Ad"}, "password"),
        ({"label": "T.C. kimlik no"}, "national_id"),
        ({"label": "Kullanıcı adı"}, "username"),
    ],
)
def test_personal_fields(given, kind):
    assert personal_kind(hints(**given)) == kind


@pytest.mark.parametrize(
    "given",
    [
        {"type": "search", "name": "name"},
        {"label": "Ürün ara", "name": "q"},
        {"label": "Ürün adı", "name": "name"},
        {"label": "Etkinlik adı"},
        {"label": "Mesajınız"},
        {"label": "Web sitesi adresi"},
        {"label": "Adet"},
        {"label": "Hediye kartı mesajı"},
        {},
    ],
)
def test_other_fields(given):
    assert personal_kind(hints(**given)) is None
