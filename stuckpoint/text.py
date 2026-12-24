"""Text comparison shared by the success sign, lists and field labels."""


def fold(text: str) -> str:
    """Ignore case and spacing. All forms of I are one letter: CSS uppercasing mixes them."""
    for i in "İIı":
        text = text.replace(i, "i")
    return " ".join(text.casefold().split())
