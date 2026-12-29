"""What the tool decides by itself, without asking the model."""
from collections import Counter
from dataclasses import dataclass, replace
from urllib.parse import parse_qsl, urlsplit

from stuckpoint.browser import Result
from stuckpoint.text import fold

MEASURED = "Ölçüldü"
UNSURE = "Belirsiz"
REPEAT_LIMIT = 3
PAGE_CHECKS = {"page_error", "hard_to_read"}  # true of the page, whether or not anyone got stuck
TEXTS_SHOWN = 3
DID = {
    "click": "Tıkladı", "type": "Yazdı", "choose": "Listeden seçti", "scroll_down": "Aşağı kaydırdı",
    "scroll_up": "Yukarı kaydırdı", "back": "Geri döndü",
}


class SuccessSign:
    """Text on the page, or an address: '/path' or 'http(s)://...'."""

    def __init__(self, value: str):
        self.value = value.strip()
        if not self.value:
            raise ValueError("The success sign is empty")
        self.is_url = self.value.startswith(("/", "http://", "https://"))

    def present(self, url: str, text: str) -> bool:
        if not self.is_url:
            return fold(self.value) in fold(text)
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
    seconds: float = 0  # how long the model took
    hard_to_read: list[dict] | None = None  # small or pale texts in the screenshot, None if not measured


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
    fix: str
    persona_mistake: bool = False  # possibly not a problem of the site
    comment: dict | None = None  # the model's opinion on this finding
    note: str = ""  # what the tool measured about a comment
    spot: tuple[int, int] | None = None  # 0-1000, where to look in the screenshot


def _finding(kind: str, message: str, fix: str, step: StepRecord, place: str = "") -> Finding:
    return Finding(
        kind, MEASURED, message, place, step.url, step.number, step.screenshot, step.thought, fix
    )


def _is_dead_click(step: StepRecord) -> bool:
    r = step.result
    return bool(
        step.kind == "click" and r and r.target
        and not r.changed and not r.blocked_url and not r.target.editable
        and not r.target.options
    )


def find_problems(steps: list[StepRecord], outcome: str) -> list[Finding]:
    """Where the persona got stuck, then what is wrong with the pages it saw."""
    findings = _add_page_errors(_find_stuck(steps, outcome), steps)
    return findings + _find_hard_to_read(steps)


def _find_stuck(steps: list[StepRecord], outcome: str) -> list[Finding]:
    """One finding per problem: an ending caused by a dead spot belongs to that spot's finding."""
    findings, reported = [], set()
    dead: dict[tuple, list[StepRecord]] = {}
    missed: dict[str, list[StepRecord]] = {}
    clicks = list(filter(_is_dead_click, steps))
    # A control that was meant even once is dead however the other presses were worded.
    meant = {(s.url, s.result.target.key) for s in clicks if s.result.intent == "match"}
    for s in clicks:
        off = s.result.intent == "miss" or s.result.target.beside
        if off and (s.url, s.result.target.key) not in meant:
            missed.setdefault(s.url, []).append(s)
            reported.add(s.number)  # nor is it a loop
        else:
            dead.setdefault((s.url, s.result.target.key), []).append(s)
    for clicks in missed.values():
        if len(clicks) < REPEAT_LIMIT:
            continue
        names = Counter(s.result.wanted or s.result.target.beside for s in clicks)
        name = names.most_common(1)[0][0]
        findings.append(replace(_finding(
            "missed_click",
            f"Kişi “{name}” öğesine basmak istedi ama {len(clicks)} kez başka bir yere bastı. "
            "Bu kişinin kendi hatası, sitenin değil.",
            "Sitede bir şey değiştirmen gerekmez.", clicks[REPEAT_LIMIT - 1], name,
        ), persona_mistake=True))
    for clicks in dead.values():
        if len(clicks) < REPEAT_LIMIT:
            continue
        reported |= {s.number for s in clicks}
        target = clicks[0].result.target
        where = f"“{target.label}” öğesine" if target.label else "Aynı öğeye"
        fix = (
            "Bir koşul eksik olduğu için çalışmıyorsa bunu yanında yaz ve eksik yeri göster. "
            "Koşul yoksa bu öğenin gerçekten çalıştığını kontrol et."
        )
        if not target.interactive:
            where = "Sayfada tıklanabilir olmayan bir yere"
            fix = "Kişi burayı tıklanabilir sandı. Tıklanabilir yap ya da öyle görünmesini engelle."
        message = f"{where} {len(clicks)} kez basıldı, sayfa hiç değişmedi."
        sure = (clicks[0].url, target.key) in meant
        if not sure:
            message += " Kişinin gerçekten buraya basmak isteyip istemediği anlaşılmıyor."
            fix = "Önce denemeyi izle. " + fix
        found = _finding("repeated_click", message, fix, clicks[REPEAT_LIMIT - 1], target.label)
        findings.append(found if sure else replace(found, label=UNSURE))
    if not steps:
        return findings
    filled: dict[tuple, list[StepRecord]] = {}
    for s in steps:
        r = s.result
        if s.kind == "type" and r and r.typed and r.target and r.target.editable and r.intent != "miss":
            filled.setdefault((s.url, r.target.key, r.target.label), []).append(s)
    for (_, _, label), fills in filled.items():
        if len(fills) < REPEAT_LIMIT:
            continue
        reported |= {s.number for s in fills}
        findings.append(_finding(
            "refilled", (f"“{label}” alanı" if label else "Aynı alan") + f" {len(fills)} kez dolduruldu.",
            "Alanın ne beklediği ve hata mesajının neyi düzelteceği açık mı, bak.",
            fills[REPEAT_LIMIT - 1], label,
        ))
    repeats = [
        s for s in steps
        if s.result and s.result.repeat and not s.result.blocked_url and s.number not in reported
    ]
    if len(repeats) >= REPEAT_LIMIT:
        done = list(dict.fromkeys(
            DID.get(s.kind, s.kind) + (f": {s.result.target.label}" if s.result.target and s.result.target.label else "")
            for s in repeats
        ))
        findings.append(replace(_finding(
            "loop",
            f"Kişi daha önce yaptığını {len(repeats)} kez yineledi ve yeni bir yere ulaşmadı ({', '.join(done[:3])}).",
            "Bu sayfadan nereye gidileceği belli mi, bak. Kişi yolu bulamadıysa doğru bağlantıyı öne çıkar.",
            repeats[REPEAT_LIMIT - 1],
        ), url=repeats[-1].url))
    last = steps[-1]
    left = [s for s in steps if s.result and s.result.blocked_url]
    if left and not findings and outcome in ("claimed_done", "step_limit", "gave_up"):
        # The tool, not the site or the persona, ended this path.
        return [_finding(
            "external_link",
            f"Kişi dış siteye giden bağlantıya bastı ({left[-1].result.blocked_url}). Araç başka siteye geçmediği için deneme burada kaldı.",
            "Görev bu bağlantıda bitiyorsa başarı işareti olarak bu adresi yaz.",
            left[-1], left[-1].result.target.label if left[-1].result.target else "",
        )]
    cause = next(
        (i for i, f in enumerate(findings) if f.url == last.url and not f.persona_mistake), None
    )
    if outcome == "claimed_done":
        message = "Kişi görevi bitirdiğini söyledi ama başarı işareti sayfada yok."
        if cause is not None:
            findings[cause] = _with_ending(findings[cause], message)
        else:
            findings.append(replace(_finding(
                "claimed_done_without_sign",
                message + " Bu sayfada takıldığı bir yer ölçülmedi, bu kişinin kendi hatası olabilir.",
                "Önce denemeyi izle. Kişi erken bıraktıysa sitede bir şey değiştirmen gerekmez.", last,
            ), persona_mistake=True))
    if outcome == "step_limit":
        message = f"{len(steps)} adımlık hak bitti, görev tamamlanmadı."
        if wasted := sum(s.kind == "invalid" for s in steps):
            message += f" Bu adımların {wasted} tanesinde model kullanılabilir bir cevap vermedi."
        if cause is not None:
            findings[cause] = _with_ending(findings[cause], message)
        else:
            findings.append(_finding(
                "step_limit", message,
                "Adımları izle. Yol uzunsa kısalt, kişi aynı yerde döndüyse önce o sorunu düzelt.", last,
            ))
    return findings


def _add_page_errors(findings: list[Finding], steps: list[StepRecord]) -> list[Finding]:
    """Errors that came together are one problem. A dead button's error goes to that button's finding."""
    groups: list[tuple[dict, StepRecord, bool]] = []
    for s in steps:
        for acted in (False, True):
            texts = {e.text: None for e in (s.result.errors if s.result else ()) if e.acted is acted}
            if texts and not any(texts.keys() & known.keys() for known, _, _ in groups):
                groups.append((texts, s, acted))
    findings = list(findings)
    for texts, s, acted in groups:
        said = ", ".join(list(texts)[:TEXTS_SHOWN])
        label = s.result.target.label if acted and s.result.target else ""
        dead = next((
            i for i, f in enumerate(findings)
            if acted and label and f.kind == "repeated_click" and (f.url, f.place) == (s.url, label)
        ), None)
        if dead is not None:
            findings[dead] = replace(
                findings[dead], message=f"{findings[dead].message} Basınca hata oluştu: {said}.",
                fix="Önce bu hatayı düzelt, sonra yeniden dene.",
            )
            continue
        when = "Sayfa açılırken ya da beklerken"
        if acted:
            when = f"“{label}” kullanılınca" if label else f"{s.number}. adımda"
        silent = " Sayfada kişiye bir şey gösterilmedi." if acted and not s.result.changed else ""
        findings.append(_finding(
            "page_error", f"{when} hata oluştu: {said}.{silent}",
            "Hatayı tarayıcının geliştirici araçlarında aç ve düzelt.", s, label,
        ))
    return findings


def _find_hard_to_read(steps: list[StepRecord]) -> list[Finding]:
    """One finding for all small or pale texts, because a site often repeats the same style."""
    seen: dict[tuple, tuple[dict, StepRecord]] = {}
    for s in steps:
        for t in s.hard_to_read or ():
            seen.setdefault((s.url, t["text"]), (t, s))
    if not seen:
        return []
    texts = sorted(seen.values(), key=lambda pair: (pair[0]["contrast"] or 21, pair[0]["px"]))
    worst, step = texts[0]
    more = f" ve {len(texts) - TEXTS_SHOWN} yazı daha" if len(texts) > TEXTS_SHOWN else ""
    return [replace(_finding(
        "hard_to_read",
        "Okunması zor yazı var: " + ", ".join(_look(t) for t, _ in texts[:TEXTS_SHOWN]) + more
        + ". Bu, kişinin burada takıldığı anlamına gelmez.",
        "Yazıları en az 12 px yap. Kontrast en az 4,5 olsun, büyük yazılarda 3 yeter.",
        step, worst["text"],
    ), spot=(worst["x"], worst["y"]))]


def _look(text: dict) -> str:
    how = [f"{text['px']:g} px".replace(".", ",")] if text["small"] else []
    how += [f"kontrast {text['contrast']}".replace(".", ",")] if text["pale"] else []
    return f"“{text['text']}” ({', '.join(how)})"


def _with_ending(finding: Finding, message: str) -> Finding:
    return replace(finding, message=f"{finding.message} {message}")
