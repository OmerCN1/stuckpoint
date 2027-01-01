"""Text comparison shared by the success sign, lists and field labels."""
from urllib.parse import urlsplit


def fold(text: str) -> str:
    """Ignore case and spacing. All forms of I are one letter: CSS uppercasing mixes them."""
    for i in "İIı":
        text = text.replace(i, "i")
    return " ".join(text.casefold().split())


def page_of(url: str) -> str:
    """The address without its site. A fragment only counts if it names a screen of its own."""
    parts = urlsplit(url)
    route = "#" + parts.fragment if parts.fragment.startswith(("/", "!")) else ""
    return parts.path + (f"?{parts.query}" if parts.query else "") + route
