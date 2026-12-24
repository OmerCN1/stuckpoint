"""Decides which form fields are personal. Those only ever get the persona's fake value."""
import re
import unicodedata

from stuckpoint.text import fold

KINDS = (
    "name", "first_name", "last_name", "username", "email", "phone", "address", "city",
    "postcode", "card", "card_expiry", "card_code", "password", "national_id",
)

AUTOCOMPLETE = {
    "name": "name", "cc-name": "name", "given-name": "first_name", "family-name": "last_name",
    "username": "username", "email": "email", "tel": "phone", "tel-national": "phone",
    "street-address": "address", "address-line1": "address", "address-line2": "address",
    "address-level2": "city", "postal-code": "postcode", "cc-number": "card",
    "cc-exp": "card_expiry", "cc-csc": "card_code", "new-password": "password",
    "current-password": "password",
}

# Words after which "ad", "name" or "adres" is not about a person.
NOT_PERSONAL = set(
    "ara arama search query urun product etkinlik event firma sirket company kupon coupon "
    "dosya file proje project takim team kampanya campaign mesaj mesaji mesajiniz message "
    "web site sitesi website url ip konu subject".split()
)
FIRST = set("ad adi adin adiniz".split())
LAST = set("soyad soyadi soyadin soyadiniz soyisim surname lastname".split())
FULL = set("isim ismi isminiz name fullname adsoyad".split())


def _words(text: str) -> set[str]:
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)  # firstName -> first Name
    text = unicodedata.normalize("NFKD", fold(text))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return set(re.findall(r"[a-z0-9]+", text))


def _kind(words: set[str]) -> str | None:
    def starts(*prefixes):
        return any(w.startswith(prefixes) for w in words)

    if starts("eposta", "email", "mail") or {"e", "posta"} <= words:
        return "email"
    if starts("sifre", "parola", "password"):
        return "password"
    if words & {"cvc", "cvv", "cvv2", "csc"} or ("guvenlik" in words and starts("kod")):
        return "card_code"
    if starts("expir", "expiry") or {"son", "kullanma"} <= words or words & {"aa", "mm"} and "yy" in words:
        return "card_expiry"
    if starts("kart", "card") and words & set("no numara numarasi number num".split()):
        return "card"
    if starts("kimlik", "tckn", "ssn") or "tc" in words:
        return "national_id"
    if starts("kullanici", "username", "login") or {"user", "name"} <= words:
        return "username"
    if starts("telefon", "phone", "gsm", "mobile") or words & {"tel", "cep"}:
        return "phone"
    if starts("adres", "address"):
        return "address"
    if starts("sehir", "city"):
        return "city"
    if starts("postcode", "zip") or words & {"posta", "postal"} and starts("kod", "code"):
        return "postcode"
    if words & LAST or {"last", "name"} <= words:
        return "name" if words & (FIRST | FULL | {"first"}) - ({"name"} if "last" in words else set()) else "last_name"
    if words & FIRST or {"first", "name"} <= words or "firstname" in words:
        return "first_name"
    if words & FULL:
        return "name"
    return None


def personal_kind(hints: dict) -> str | None:
    """`hints` has the field's type, autocomplete, label, placeholder, name and id."""
    if hints["type"] == "password":
        return "password"
    if hints["type"] == "search":
        return None
    for token in hints["autocomplete"].split():
        if token in AUTOCOMPLETE:
            return AUTOCOMPLETE[token]
    if hints["type"] == "email":
        return "email"
    for source in ("label", "placeholder", "name", "id"):  # what a person reads comes first
        words = _words(hints[source])
        if words & NOT_PERSONAL:
            return None
        if kind := _kind(words):
            return kind
    return "phone" if hints["type"] == "tel" else None
