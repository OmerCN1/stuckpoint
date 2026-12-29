"""What the tool decides by itself, without asking the model."""
from collections import Counter
from dataclasses import dataclass, replace
from urllib.parse import parse_qsl, urlsplit

from stuckpoint.browser import Result
from stuckpoint.text import fold

MEASURED = "Ölçüldü"
UNSURE = "Belirsiz"
REPEAT_LIMIT = 3
NEAR = 20  # of 1000: the same control pressed again, though the page put something before it
PAGE_CHECKS = {"page_error", "hard_to_read"}  # true of the page, whether or not anyone got stuck
TEXTS_SHOWN = 3
CONTROLS_SHOWN = 4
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
    controls: list[str] | None = None  # the names on screen, only kept when the persona gave up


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
    findings, reported = _find_unseen(steps, outcome)
    dead: dict[tuple, list[StepRecord]] = {}
    missed: dict[str, list[StepRecord]] = {}
    clicks = [s for s in steps if _is_dead_click(s) and s.number not in reported]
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
    if outcome == "gave_up":
        if cause is not None:
            findings[cause] = _with_ending(findings[cause], "Kişi vazgeçti.")
        else:
            findings.append(_gave_up(steps))
    return findings


def _gave_up(steps: list[StepRecord]) -> Finding:
    """Nobody measured why, so this blames neither the site nor the persona."""
    last = steps[-1]
    used = {
        fold(s.result.target.label) for s in steps
        if s.kind in ("click", "type", "choose") and s.result and s.result.target
    }
    untried = [name for name in last.controls or () if fold(name) not in used]
    message = f"Kişi {last.number}. adımda bu sayfada vazgeçti. Nedenini araç bilmiyor."
    fix = "Denemeyi izle. Denedikleri neden işe yaramadı, sayfa bunu açıkça söylüyor mu, bak."
    if untried:
        more = f" ve {len(untried) - CONTROLS_SHOWN} öğe daha" if len(untried) > CONTROLS_SHOWN else ""
        names = ", ".join(f"“{name}”" for name in untried[:CONTROLS_SHOWN])
        fix = "Denemeyi izle. Göreve giden yol bu sayfada görünüyor mu ve adından anlaşılıyor mu, bak."
        message += f" Ekranda olup hiç denemedikleri: {names}{more}."
    return replace(_finding("gave_up", message, fix, last), label=UNSURE)


def _find_unseen(steps: list[StepRecord], outcome: str) -> tuple[list[Finding], set[int]]:
    """Answers that came outside the window, and the steps that belong to them.

    Much changes out of sight without harm, a counter in the page's header for one. So it only
    counts if the persona then pressed the same control again or stopped.
    """
    findings, reported = [], set()
    steps = [s for s in steps if s.kind != "invalid"]
    for i, s in enumerate(steps):
        r = s.result
        if s.number in reported or not (r and r.unseen and r.target and r.target.interactive) or r.intent == "miss":
            continue
        after = steps[i + 1] if i + 1 < len(steps) else None
        if after is None and outcome != "step_limit":
            continue
        if after and after.kind not in ("done", "give_up") and not _same_control(s, after):
            continue
        again = [
            t for t in steps[i + 1:]
            if _same_control(s, t) and (t is after or t.result.unseen or not t.result.changed)
        ]
        reported |= {s.number, *(t.number for t in again)}
        name = f"“{r.target.label}” öğesine" if r.target.label else "Bir öğeye"
        texts = ", ".join(f"“{t}”" for t in r.unseen[:TEXTS_SHOWN])
        message = f"{name} basılınca değişen her şey pencerenin dışında kaldı: {texts}"
        if not r.unseen[:TEXTS_SHOWN][-1].endswith((".", "!", "?")):
            message += "."
        if again:
            message += f" Kişi aynı öğeye {len(again)} kez daha bastı."
        findings.append(_finding(
            "unseen_answer", message, "Cevabı basılan öğenin yanında göster ya da sayfayı cevaba kaydır.",
            s, r.target.label,
        ))
    return findings, reported


def _same_control(a: StepRecord, b: StepRecord) -> bool:
    if b.kind != "click" or not b.result or not b.result.target or b.url.split("#")[0] != a.url.split("#")[0]:
        return False
    one, other = a.result.target, b.result.target
    near = None not in (a.x, a.y, b.x, b.y) and abs(a.x - b.x) <= NEAR and abs(a.y - b.y) <= NEAR
    return one.label == other.label and (one.key == other.key or bool(one.label) and near)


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
