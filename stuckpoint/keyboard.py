"""Goes to a control the way someone without a mouse has to: with Tab, and with the arrow keys inside a group.

The persona still says where on the picture it wants to be. Real key presses then show whether the
keyboard gets there, so nothing here is worked out from the page's code alone.
"""
from collections.abc import Callable
from dataclasses import dataclass

from playwright.sync_api import ElementHandle, Error, Frame, Page

MOST_TABS = 300
MOST_ARROWS = 60
SAME_STOP = 12  # a date field or a video player takes several presses of Tab, a trap takes all of them

REACHED = "reached"
UNREACHABLE = "unreachable"
PERHAPS = "perhaps_unreachable"  # it may not be a control, or another key may lead to it
NOTHING = "nothing"
OFF = "off"
SEVERAL = "several"
GONE = "gone"
TOO_FAR = "too_far"
NOT_PRESSED = {UNREACHABLE, PERHAPS, SEVERAL, GONE, TOO_FAR}  # it is there, but was never pressed
NOTES = {
    UNREACHABLE: "You pressed Tab all the way round the page and it never stopped there. You cannot use it without a mouse.",
    PERHAPS: "You pressed Tab all the way round the page and could not get there with the keyboard.",
    NOTHING: "There is nothing there that can be pressed.",
    OFF: "It is switched off, so the keyboard skips it.",
    SEVERAL: "There is more than one thing to press there. Point at one of them.",
    GONE: "It went away while you were moving to it with the keyboard.",
    TOO_FAR: f"You pressed Tab {MOST_TABS} times and were still not there.",
}

# Shared by the scripts below. `up` also leaves a shadow root.
HELPERS = """
  const focused = () => {
    let a = document.activeElement;
    while (a?.shadowRoot?.activeElement) a = a.shadowRoot.activeElement;
    return a;
  };
  const up = n => n.parentElement ?? (n.getRootNode() instanceof ShadowRoot ? n.getRootNode().host : null);
  const within = (n, outer) => { for (; n; n = up(n)) if (n === outer) return true; return false; };
"""

# What someone who points at x, y wants to use, or the frame to look in next.
AIM_JS = "([x, y, controls]) => {" + HELPERS + """
  let e = document.elementFromPoint(x, y);
  while (e?.shadowRoot?.elementFromPoint(x, y) && e.shadowRoot.elementFromPoint(x, y) !== e)
    e = e.shadowRoot.elementFromPoint(x, y);
  if (!e || e.tagName === 'IFRAME') return {aim: e, frame: !!e};
  let aim = e.closest(controls);
  if (aim?.tagName === 'LABEL') aim = aim.control ?? aim.parentElement?.closest(controls) ?? null;
  const sure = !!aim;
  // Not marked as a control, but it takes the focus or the pointer turns into a hand over it.
  let hand = true;
  for (let n = e; !sure && n && n !== document.body && n !== document.documentElement; n = up(n)) {
    if (n.hasAttribute('tabindex') && n.tabIndex >= 0) { aim = n; break; }
    hand &&= getComputedStyle(n).cursor === 'pointer';
    if (hand) aim = n;
  }
  if (!aim) return {aim: null};
  const shown = aim.contains(e) ? aim : e;  // a hidden field may have a label that can be seen
  const off = aim.matches(':disabled') || (aim.tabIndex < 0 && aim.getAttribute('aria-disabled') === 'true');
  let several = false;
  if (!off && aim.tabIndex < 0) {
    const inner = [...aim.querySelectorAll('a[href],button,input,select,textarea,[tabindex]')]
      .filter(c => c.tabIndex >= 0 && !c.matches(':disabled') && c.getClientRects().length);
    several = inner.length > 1;
    if (inner.length === 1) aim = inner[0];
  }
  return {aim, shown, sure, off, several};
}"""

# Where the keyboard is, seen from the control that is wanted.
STATE_JS = "([aim, shown, controls]) => {" + HELPERS + """
  if (!aim.isConnected || !shown.getClientRects().length || getComputedStyle(shown).visibility === 'hidden')
    return {gone: true};
  const a = focused();
  if (!a || a === document.body) return {};
  const picked = a.getRootNode().getElementById?.(a.getAttribute('aria-activedescendant') ?? '');
  const twin = a.tagName === 'A' && aim.tagName === 'A' && aim.hasAttribute('href') && a.href === aim.href;
  if (a === aim || twin || (a.matches(controls) && within(aim, a)) || (picked && (within(aim, picked) || within(picked, aim))))
    return {here: true};
  // Tab enters such a group once. The arrow keys move inside it.
  const GROUPS = '[role=tablist],[role=menu],[role=menubar],[role=listbox],[role=radiogroup],[role=toolbar],[role=tree],[role=grid]';
  const group = aim.closest(GROUPS);
  const linked = ['aria-controls', 'aria-owns'].flatMap(n => (a.getAttribute(n) ?? '').split(/\\s+/)).filter(Boolean)
    .some(id => { const o = a.getRootNode().getElementById?.(id); return o && within(aim, o); });
  const radios = a.type === 'radio' && aim.type === 'radio' && a.name && a.name === aim.name && a.form === aim.form;
  return {group: !!(radios || linked || (group && within(a, group)))};
}"""

# 'new', 'same' as at the last press, 'again' or 'none', for each stop of the walk.
STOP_JS = "seen => {" + HELPERS + """
  const a = focused();
  if (!a || a === document.body || a === document.documentElement) { seen.last = null; return 'none'; }
  const picked = a.getAttribute('aria-activedescendant') ?? '';
  const known = seen.stops.get(a) ?? new Set(), old = known.has(picked);
  seen.stops.set(a, known.add(picked));
  const same = seen.last === a;
  seen.last = a;
  return !old ? 'new' : same ? 'same' : 'again';
}"""

# The keys that use a control once the keyboard is on it. The second is tried if the first does nothing.
KEYS_JS = """(aim) => {
  const type = aim.tagName === 'INPUT' ? aim.type : '', role = aim.getAttribute('role');
  const pressed = ['button', 'submit', 'reset', 'image', 'file', 'color'];
  if (aim.isContentEditable || ['SELECT', 'TEXTAREA'].includes(aim.tagName)) return [];
  if (['checkbox', 'radio'].includes(type)) return [' '];
  if (type) return pressed.includes(type) ? ['Enter'] : [];
  if (['A', 'BUTTON', 'SUMMARY', 'AREA'].includes(aim.tagName)) return ['Enter'];
  return ['checkbox', 'radio', 'switch'].includes(role) ? [' ', 'Enter'] : ['Enter', ' '];
}"""

# Page Down would change the value of these, or only scroll inside them.
LET_GO_JS = "() => {" + HELPERS + """
  const a = focused();
  if (a?.matches('select,textarea,input[type=range],input[type=number],[contenteditable]')) a.blur();
}"""


@dataclass(frozen=True)
class Walk:
    status: str
    tabs: int = 0
    aim: ElementHandle | None = None
    keys: tuple[str, ...] = ()
    before: list | None = None  # the page once the keyboard had arrived, before it was used


def go_to(page: Page, x: float, y: float, controls: str, look: Callable[[], list]) -> Walk:
    """Move the keyboard to what is at x, y. `look` gives the page once it has stopped moving."""
    try:
        return _go_to(page, x, y, controls, look)
    except Error:  # moving there changed the page itself
        return Walk(GONE)


def let_go(page: Page):
    try:
        page.evaluate(LET_GO_JS)
    except Error:
        pass


def _go_to(page, x, y, controls, look) -> Walk:
    frame, frames = page.main_frame, []  # the frames on the way to the control
    while True:
        found = frame.evaluate_handle(AIM_JS, [x, y, controls])
        facts = found.evaluate("({frame, sure, off, several}) => ({frame, sure, off, several})")
        aim = found.get_property("aim").as_element()
        inner = aim.content_frame() if aim and facts.get("frame") else None
        if not inner:
            break
        left, top = aim.evaluate(
            "e => { const r = e.getBoundingClientRect(); return [r.x + e.clientLeft, r.y + e.clientTop]; }"
        )
        x, y = x - left, y - top
        frames.append((frame, aim))
        frame = inner
    if aim is None or facts.get("frame"):
        return Walk(NOTHING)
    if facts["off"]:
        return Walk(OFF)
    if facts["several"]:
        return Walk(SEVERAL)

    shown = found.get_property("shown")

    def state() -> dict:
        if any(not outer.evaluate("e => e.getRootNode().activeElement === e", e) for outer, e in frames):
            return {}
        return frame.evaluate(STATE_JS, [aim, shown, controls])

    def reached(tabs, before=None):
        return Walk(REACHED, tabs, aim, tuple(aim.evaluate(KEYS_JS)), before or look())

    scrolled = page.evaluate("[scrollX, scrollY]")
    stops, tabs, same, ends, in_group = _Stops(), 0, 0, 0, False
    while True:
        now = state()
        if now.get("here"):
            return reached(tabs)
        if now.get("gone"):
            return Walk(GONE, tabs)
        if now.get("group") and not in_group:
            in_group, before = True, look()  # an arrow key can already pick what it lands on
            for key in ("ArrowDown", "ArrowRight"):
                if _arrows(page, frame, key, state):
                    return reached(tabs, before)
        if tabs == MOST_TABS:
            return Walk(TOO_FAR, tabs)
        page.keyboard.press("Tab")
        tabs += 1
        stop = stops.look(page.main_frame)
        same = same + 1 if stop == "same" else 0
        ends += stop == "none"
        if stop == "again" or same == SAME_STOP or ends == 2:
            break
    now = state()
    if now.get("here"):
        return reached(tabs)
    page.evaluate("([x, y]) => scrollTo({left: x, top: y, behavior: 'instant'})", scrolled)
    if now.get("gone"):
        return Walk(GONE, tabs)
    return Walk(UNREACHABLE if facts["sure"] and not in_group else PERHAPS, tabs)


def _arrows(page: Page, frame: Frame, key: str, state: Callable[[], dict]) -> bool:
    stops = _Stops()
    stops.look(page.main_frame)
    for _ in range(MOST_ARROWS):
        page.keyboard.press(key)
        now = state()
        if now.get("here"):
            return True
        if not now.get("group") or stops.look(page.main_frame) in ("again", "same", "none"):
            return False
    return False


class _Stops:
    """Remembers which elements had the focus, also inside frames."""

    def __init__(self):
        self._seen = {}

    def look(self, frame: Frame) -> str:
        active = frame.evaluate_handle("() => {" + HELPERS + " return focused(); }").as_element()
        inner = active.content_frame() if active else None
        if inner:
            return self.look(inner)
        if frame not in self._seen:
            self._seen[frame] = frame.evaluate_handle("() => ({stops: new Map(), last: null})")
        return frame.evaluate(STOP_JS, self._seen[frame])
