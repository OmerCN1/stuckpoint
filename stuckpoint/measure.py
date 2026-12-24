"""What the tool decides by itself, without asking the model."""
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlsplit

from stuckpoint.browser import Result

MEASURED = "Ölçüldü"
REPEAT_LIMIT = 3


def _fold(text: str) -> str:
    """Ignore case and spacing. All forms of I are one letter: CSS uppercasing mixes them."""
    for i in "İIı":
        text = text.replace(i, "i")
    return " ".join(text.casefold().split())


class SuccessSign:
    """Text on the page, or an address: '/path' or 'http(s)://...'."""

    def __init__(self, value: str):
        self.value = value.strip()
        if not self.value:
            raise ValueError("The success sign is empty")
        self.is_url = self.value.startswith(("/", "http://", "https://"))

    def present(self, url: str, text: str) -> bool:
        if not self.is_url:
            return _fold(self.value) in _fold(text)
        want, have = urlsplit(self.value), urlsplit(url)
        if want.netloc and (want.scheme, want.netloc) != (have.scheme, have.netloc):
            return False
        return (
            want.path.rstrip("/") == have.path.rstrip("/")
            and set(parse_qsl(want.query)) <= set(parse_qsl(have.query))
            and want.fragment in ("", have.fragment)
        )


@dataclass(frozen=True)
class StepRecord:
    number: int
    kind: str
    thought: str
    url: str  # the page the step was taken on
    result: Result | None
    screenshot: str  # what the persona saw before acting
    text: str = ""
    x: int | None = None  # 0-1000, only for click and type
    y: int | None = None
    error: str = ""


@dataclass(frozen=True)
class Finding:
    kind: str
    label: str
    message: str
    place: str
    url: str
    step: int
    screenshot: str
    thought: str


def _finding(kind: str, message: str, step: StepRecord, place: str = "") -> Finding:
    return Finding(kind, MEASURED, message, place, step.url, step.number, step.screenshot, step.thought)


def _is_dead_click(step: StepRecord) -> bool:
    r = step.result
    return bool(
        step.kind == "click" and r and r.target
        and not r.changed and not r.blocked_url and not r.target.editable
    )


def find_problems(steps: list[StepRecord], outcome: str) -> list[Finding]:
    findings = []
    dead: dict[tuple, list[StepRecord]] = {}
    for s in filter(_is_dead_click, steps):
        dead.setdefault((s.url, s.result.target.key), []).append(s)
    for clicks in dead.values():
        if len(clicks) < REPEAT_LIMIT:
            continue
        target = clicks[0].result.target
        where = f"“{target.label}” öğesine" if target.label else "Aynı öğeye"
        if not target.interactive:
            where = "Sayfada tıklanabilir olmayan bir yere"
        findings.append(_finding(
            "repeated_click", f"{where} {len(clicks)} kez basıldı, sayfa hiç değişmedi.",
            clicks[REPEAT_LIMIT - 1], target.label,
        ))
    if steps and outcome == "claimed_done":
        findings.append(_finding(
            "claimed_done_without_sign",
            "Kişi görevi bitirdiğini söyledi ama başarı işareti sayfada yok.", steps[-1],
        ))
    if steps and outcome == "step_limit":
        findings.append(_finding(
            "step_limit", f"{len(steps)} adımlık hak bitti, görev tamamlanmadı.", steps[-1],
        ))
    return findings
