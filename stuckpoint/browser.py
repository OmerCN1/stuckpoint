"""Drives a real browser: takes screenshots, performs actions, reports what happened."""
import subprocess
import sys
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from playwright.sync_api import Browser, Error, Page, Playwright, sync_playwright

from stuckpoint import keyboard
from stuckpoint.actions import Action
from stuckpoint.fields import personal_kind
from stuckpoint.intent import compare
from stuckpoint.legibility import check_text
from stuckpoint.text import fold
from stuckpoint.untried import PATH_JS, Coverage

SCROLL_PART = 0.64  # of the window height
RESPONSE_WAIT = 1.5  # seconds a page gets to start reacting
SETTLE_WAIT = 3.0  # further seconds it gets to stop changing
POLL = 0.15
BESIDE_PX = 40  # a click this close to a control was probably meant for it

# What a person could see of each element: [shape, focused, colour, class and style, in sight, words].
# Focus styles recolour a control without the page having reacted, so in a focused control a new
# colour only counts when its class or style attribute changed too. "In sight" is the shape again, cut
# off at the edges of the window, and empty for what lies outside it or draws nothing itself. "Words"
# is the element's own text, if scrolling can bring it into sight.
SNAPSHOT_JS = r"""() => {
  const seen = {}, focused = document.activeElement, whole = document.scrollingElement ?? document.documentElement;
  const DRAWN = ['IMG', 'VIDEO', 'CANVAS', 'IFRAME', 'INPUT', 'SELECT', 'TEXTAREA', 'PROGRESS', 'METER'];
  const inSight = (e, r, s, text, state) => {
    if (e === document.body || e === document.documentElement) return e.tagName;  // fills the window whatever its size
    const drawn = text || DRAWN.includes(e.tagName) || e instanceof SVGElement || s.backgroundImage !== 'none'
      || s.boxShadow !== 'none' || !/^rgba\(.*, 0\)$/.test(s.backgroundColor)
      || ['Top', 'Right', 'Bottom', 'Left'].some(side => parseFloat(s['border' + side + 'Width']));
    if (!drawn || r.bottom <= 0 || r.right <= 0 || r.top >= innerHeight || r.left >= innerWidth) return '';
    const cut = text ? [r.x, r.y] : [Math.max(r.x, 0), Math.max(r.y, 0)];
    return [e.tagName, text, ...[...cut, Math.min(r.right, innerWidth), Math.min(r.bottom, innerHeight)].map(Math.round),
      ...state].join('|');
  };
  const walk = (root, prefix) => [...root.children].forEach((e, i) => {
    const path = prefix + '.' + i;
    if (e.shadowRoot) walk(e.shadowRoot, path + 's');
    walk(e, path);
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (!r.width || !r.height || s.visibility !== 'visible' || s.opacity === '0') return;
    const text = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data.trim()).join(' '), words = text.trim();
    const aria = ['expanded', 'selected', 'checked', 'pressed', 'invalid'].map(a => e.getAttribute('aria-' + a));
    const state = [e.value ?? '', e.checked ?? '', e.disabled ?? '', e.currentSrc ?? '', ...aria];
    const reachable = r.width > 1 && r.height > 1 && r.right + scrollX > 0 && r.bottom + scrollY > 0
      && r.left + scrollX < whole.scrollWidth && r.top + scrollY < whole.scrollHeight;
    seen[path] = [
      [e.tagName, text, Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height), ...state].join('|'),
      !!(focused && focused !== document.body && focused.contains(e)),
      s.color + s.backgroundColor + s.backgroundImage,
      (e.getAttribute('class') ?? '') + '|' + (e.getAttribute('style') ?? ''),
      inSight(e, r, s, words, state),
      reachable && !['SCRIPT', 'STYLE', 'OPTION'].includes(e.tagName) ? words.replace(/\s+/g, ' ').slice(0, 120) : '',
    ];
  });
  walk(document, '');
  return seen;
}"""

CONTROLS = (
    "a,button,input,select,textarea,label,summary,iframe,[onclick],"
    '[contenteditable=""],[contenteditable=true],[role=button],[role=link],[role=checkbox],'
    "[role=radio],[role=tab],[role=menuitem],[role=option],[role=switch]"
)

# The names of the controls that can be seen and used now, in the order of the page.
CONTROLS_JS = r"""selector => {
  const names = [];
  for (const c of document.querySelectorAll(selector)) {
    const r = c.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
    const top = document.elementFromPoint(x, y);  // null outside the window
    if (!top || !c.contains(top) || c.matches(':disabled,[aria-disabled=true]')) continue;
    const name = c.getAttribute('aria-label') || c.labels?.[0]?.innerText || c.innerText || c.placeholder
      || (['button', 'submit'].includes(c.type) ? c.value : '') || c.title || '';
    names.push(name.trim().replace(/\s+/g, ' ').slice(0, 80));
  }
  return [...new Set(names.filter(Boolean))];
}"""

TARGET_JS = """([x, y, selected]) => {
  THE_PATH
  let e = selected ? document.activeElement : document.elementFromPoint(x, y);
  while (!selected && e?.shadowRoot?.elementFromPoint(x, y) && e.shadowRoot.elementFromPoint(x, y) !== e)
    e = e.shadowRoot.elementFromPoint(x, y);
  while (selected && e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement;
  if (!e) return null;
  const CONTROLS = 'THE_CONTROLS';
  const control = e.closest(CONTROLS);
  const interactive = !!control || getComputedStyle(e).cursor === 'pointer';
  e = control || e;
  const path = pathOf(e);
  if (e.tagName === 'IFRAME') path.push('at', Math.round(x / 20), Math.round(y / 20));
  const notText = ['button', 'submit', 'reset', 'image', 'checkbox', 'radio', 'file', 'range', 'color'];
  const editable = !e.disabled && !e.readOnly && (e.isContentEditable || e.tagName === 'TEXTAREA'
    || (e.tagName === 'INPUT' && !notText.includes(e.type)));
  const buttonText = e.tagName === 'INPUT' && !editable ? e.value : '';
  const tidy = text => text.trim().replace(/\\s+/g, ' ').slice(0, 80);
  const label = !interactive ? '' : e.getAttribute('aria-label') || e.labels?.[0]?.innerText
    || e.innerText || e.placeholder || (['on', ''].includes(buttonText) ? '' : buttonText)
    || e.title || e.name || e.id || '';
  let beside = '', nearest = BESIDE_PX;
  const nameOf = c => tidy(c.getAttribute('aria-label') || c.labels?.[0]?.innerText || c.innerText
    || c.placeholder || (c.type === 'button' || c.type === 'submit' ? c.value : '') || '');
  const controls = [];
  for (const c of document.querySelectorAll(CONTROLS)) {
    const r = c.getBoundingClientRect();
    if (!r.width || !r.height || getComputedStyle(c).visibility !== 'visible') continue;
    if (r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth && controls.length < 300)
      controls.push(nameOf(c));
    if (interactive) continue;
    const away = Math.hypot(Math.max(r.x - x, 0, x - r.right), Math.max(r.y - y, 0, y - r.bottom));
    if (away <= nearest) {
      nearest = away;
      beside = nameOf(c) || c.tagName.toLowerCase();
    }
  }
  const options = e.tagName === 'SELECT' && !e.disabled
    ? [...e.options].filter(o => !o.disabled).map(o => o.label.trim()) : [];
  let nearby = e.getAttribute('aria-label') || e.labels?.[0]?.innerText || '';
  if (!nearby && !e.placeholder && e.parentElement?.innerText?.length < 60)
    nearby = e.parentElement.innerText;
  // The text of a list is all its options, not its name.
  const text = e.tagName === 'SELECT' || (e.innerText ?? '').length > 80 ? '' : tidy(e.innerText ?? '');
  const hints = {type: e.type || 'text', autocomplete: e.getAttribute('autocomplete') || '',
    label: nearby, placeholder: e.placeholder || '', name: e.getAttribute('name') || '', id: e.id || ''};
  return {key: path.join('.'), label: tidy(label), interactive, editable, options, beside, hints, controls, text};
}""".replace("BESIDE_PX", str(BESIDE_PX)).replace("THE_CONTROLS", CONTROLS).replace("THE_PATH", PATH_JS)


LIST_JS = """([x, y]) => {
  let e = document.elementFromPoint(x, y);
  while (e?.shadowRoot?.elementFromPoint(x, y) && e.shadowRoot.elementFromPoint(x, y) !== e)
    e = e.shadowRoot.elementFromPoint(x, y);
  return e.closest('select');
}"""


@dataclass(frozen=True)
class Target:
    """What was under the pointer. `key` is the same for the same element."""

    key: str
    label: str
    interactive: bool
    editable: bool
    options: tuple[str, ...] = ()  # of a list: the browser draws them outside the screenshot
    beside: str = ""  # the control that was narrowly missed
    twins: int = 0  # other controls on screen with the same name


@dataclass(frozen=True)
class PageError:
    """Something that went wrong inside the page."""

    text: str
    acted: bool  # it came with the persona's action, not while loading or waiting


@dataclass(frozen=True)
class Result:
    """What an action did, as seen by the tool."""

    changed: bool
    target: Target | None = None
    blocked_url: str | None = None
    dialogs: list[str] = field(default_factory=list)
    typed: str = ""  # what really went into the field
    note: str = ""  # why nothing was done, for the persona
    repeat: bool = False  # the same action had already led to the same state
    intent: str = ""  # of a click or typing: "match", "miss" or "unsure", see intent.py
    wanted: str = ""  # the control the persona named
    errors: tuple[PageError, ...] = ()
    unseen: tuple[str, ...] = ()  # new text, when all that a click changed lies outside the window
    reach: str = ""  # without a mouse: how the way to the control ended, see keyboard.py
    tabs: int = 0  # how often Tab was pressed on that way


def open_browser(playwright: Playwright) -> Browser:
    """The full browser can use the graphics card, which pages with a 3D scene need badly."""
    try:
        return playwright.chromium.launch(channel="chromium")
    except Error:
        return playwright.chromium.launch()


class DownloadError(Exception):
    """The text is for the user."""


def browser_missing(e: Exception) -> bool:
    return "Executable doesn't exist" in str(e)


def get_browser():
    """Downloads Chromium if it is missing, as on the first start and after an update of Playwright."""
    try:
        with sync_playwright() as playwright:
            open_browser(playwright).close()
    except Error as e:
        if not browser_missing(e):
            return  # the run says what is wrong
        print("Downloading the Chromium browser that the personas use. This is needed only once.", file=sys.stderr)
        # stdout belongs to the result of `stuckpoint run`
        done = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], stdout=sys.stderr)
        if done.returncode:
            raise DownloadError(
                "The browser could not be downloaded. Check your internet connection and try again."
            ) from None


@dataclass(frozen=True)
class Size:
    width: int
    height: int
    touch: bool = False


SIZES = {"laptop": Size(1280, 800), "tablet": Size(820, 1180, True), "phone": Size(390, 844, True)}


def origin(url: str) -> tuple:
    p = urlsplit(url)
    return p.scheme, p.hostname, p.port or {"http": 80, "https": 443}.get(p.scheme)


class BrowserDriver:
    """One persona's browser. It starts clean and stays on the origin it was given."""

    def __init__(self, browser: Browser, url: str, identity: dict[str, str], size: Size = SIZES["laptop"],
                 mouse: bool = True):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"Not a web address: {url!r}")
        self._origin = origin(url)
        self._identity = identity
        self._mouse = mouse  # without it, every action goes through the keyboard
        self.size = size
        self._open_list = None
        self._idle: list[dict] | None = None  # the page when the persona began to look at it
        self._moving: dict[str, set] = {}  # per address, the elements that change by themselves
        self._past: list[tuple] = []  # what was done where, and what came of it
        self._blocked: str | None = None
        self._dialogs: list[str] = []
        self._errors: list[str] = []  # not yet part of a step
        self._pages: list[Page] = []
        self.coverage = Coverage()
        self._context = browser.new_context(
            viewport={"width": size.width, "height": size.height}, accept_downloads=False,
            has_touch=size.touch, is_mobile=size.touch,
        )
        try:
            self._context.on("page", self._add_page)
            self._context.on("response", self._note_response)
            self._context.route("**/*", self._guard)
            self._context.new_page()
            response = self.page.goto(url)
            self.first_status = response.status if response else 200
            self._origin = origin(self.page.url)  # follow http -> https or www redirects
            self._last_url = self.page.url
        except BaseException:
            self.close()
            raise

    @property
    def page(self) -> Page:
        return self._pages[-1]

    def close(self):
        self._context.close()

    def screenshot(self) -> bytes:
        self._leave_other_sites()  # a redirect may have finished after the last action
        self._idle = self._snapshot()
        self.coverage.look(self.page, CONTROLS)
        return self.page.screenshot(animations="disabled")

    def check_text(self) -> dict | None:
        return check_text(self.page)

    def controls(self) -> list[str]:
        """The names of the controls on screen, without those inside frames."""
        try:
            return self.page.evaluate(CONTROLS_JS, CONTROLS)
        except Error:  # the page was being replaced
            return []

    def visible_text(self) -> str:
        texts = []
        for frame in self.page.frames:
            try:
                texts.append(frame.evaluate("document.body?.innerText ?? ''"))
            except Error:
                pass  # the frame went away or is still loading
        return "\n".join(texts)

    def perform(self, action: Action) -> Result:
        self._blocked, self._dialogs = None, []
        errors = self._take_errors(False)
        page_before = self.page
        url_before = self.page.url
        before = self._snapshot()
        self._note_moving(before)
        start = before
        target, typed, note, intent, wanted = None, "", "", "", ""
        open_list, self._open_list = self._open_list, None
        walk = None

        if action.kind in ("click", "type"):
            # A page without a phone layout is shown zoomed out, so its own size can differ from ours.
            width, height = self.page.evaluate("[visualViewport.width, visualViewport.height]")
            x, y = min(action.x / 1000 * width, width - 1), min(action.y / 1000 * height, height - 1)
            # Someone who has just clicked a field types without pointing at it again.
            selected = action.kind == "type" and action.x == action.y == 0
            places = self.coverage.look(self.page, CONTROLS)
            found = self.page.evaluate(TARGET_JS, [x, y, selected])
            hints, controls, text = (found.pop(k) if found else None for k in ("hints", "controls", "text"))
            target = Target(**{**found, "options": tuple(found["options"]),
                               "twins": max(0, controls.count(found["label"]) - 1)}) if found else None
            if target:
                intent, wanted = compare(action.thought, target.label, text, controls)
            if not selected and not self._mouse:
                walk = keyboard.go_to(self.page, x, y, CONTROLS, self._settled)
                note = keyboard.NOTES.get(walk.status, "")
                before = walk.before or before
            elif not selected:
                self.page.mouse.move(x, y)
                time.sleep(POLL)
                before = _with_colours(before, self._snapshot())
            there = not walk or walk.status == keyboard.REACHED
            if there and target:
                self.coverage.use(places, target.key)
            if not there:
                pass
            elif target and target.options:
                # A real click would open the system's own menu, which no screenshot shows.
                self._open_list = open_list if selected else walk.aim if walk else (
                    self.page.evaluate_handle(LIST_JS, [x, y]).as_element()
                )
                if self._open_list:
                    self._open_list.focus()
            elif walk:
                if action.kind == "click" and walk.keys:
                    self.page.keyboard.press(walk.keys[0])
            elif not selected:
                self.page.mouse.click(x, y)
            if not there:
                pass
            elif action.kind == "type" and target and target.editable:
                typed, note = self._text_for(hints, action.text)
                if typed:
                    self.page.keyboard.press("ControlOrMeta+A")
                    self.page.keyboard.type(typed)
            elif action.kind == "type" and target and target.options:
                note = "This is a list. Use choose to pick an option."
            elif action.kind == "type":
                note = "There was no text field there, so nothing was typed."
        elif action.kind == "choose":
            note = self._choose(open_list, action.text)
        elif action.kind in ("scroll_down", "scroll_up") and not self._mouse:
            keyboard.let_go(self.page)
            self.page.keyboard.press("PageDown" if action.kind == "scroll_down" else "PageUp")
        elif action.kind == "scroll_down":
            self.page.mouse.wheel(0, self.size.height * SCROLL_PART)
        elif action.kind == "scroll_up":
            self.page.mouse.wheel(0, -self.size.height * SCROLL_PART)
        elif action.kind == "back":
            self._back()

        def reacted(now):
            return bool(
                self._dialogs or self._blocked or self.page is not page_before
                or self.page.url != url_before or self._differs(before, now)
            )

        now = self._wait(reacted)
        if walk and action.kind == "click" and len(walk.keys) > 1 and not reacted(now):
            now = self._press_second(walk.keys[1], reacted)
        self._leave_other_sites()
        changed = reacted(now) if not self._blocked else (
            self.page is not page_before or self._differs(before, self._snapshot())
        )
        unseen = ()
        if action.kind == "click" and there and changed and self.page is page_before and not (self._dialogs or self._blocked) \
                and _address(self.page.url) == _address(url_before):
            unseen = self._unseen(before, now)
        self._last_url = self.page.url
        what = (action.kind, target.key if target else "", typed or action.text)
        repeat = self._seen_before(url_before, start, what, now)
        return Result(changed, target, self._blocked, list(self._dialogs), typed, note, repeat, intent, wanted,
                      errors + self._take_errors(True), unseen, walk.status if walk else "", walk.tabs if walk else 0)

    def _take_errors(self, acted: bool) -> tuple[PageError, ...]:
        found, self._errors = dict.fromkeys(self._errors), []
        return tuple(PageError(text, acted) for text in found)

    def _note_response(self, response):
        """Only what cannot be the site's normal answer. 400, 401, 403 and 422 can be."""
        if response.status not in (404, 410) and response.status < 500:
            return
        where = urlsplit(response.url)
        if origin(response.url) == self._origin and where.path != "/favicon.ico":
            self._errors.append(f"the server answered “{where.path[:120]}” with {response.status}")

    def _note_script_error(self, error):
        self._errors.append(f"the page’s code stopped ({' '.join(str(error.message).split())[:160]})")

    def _note_moving(self, now: list[dict]):
        """Whatever changed while the persona was only looking changes by itself."""
        if self._idle and len(self._idle) == len(now):
            moving = self._moving.setdefault(self.page.url, set())
            for i, (a, b) in enumerate(zip(self._idle, now)):
                # Only shape and colour: taking a picture leaves an empty style attribute on fields.
                moving |= {
                    (i, path) for path in a.keys() | b.keys()
                    if a.get(path, "")[0:3:2] != b.get(path, "")[0:3:2]
                }
        self._idle = None

    def _differs(self, a: list[dict], b: list[dict]) -> bool:
        """Whether a person would see a difference that the page did not make by itself."""
        if len(a) != len(b):
            return True
        moving = self._moving.get(self.page.url, set())
        for i, (before, after) in enumerate(zip(a, b)):
            for path in before.keys() | after.keys():
                if (i, path) not in moving and _element_differs(before.get(path), after.get(path)):
                    return True
        return False

    def _unseen(self, a: list[dict], b: list[dict]) -> tuple[str, ...]:
        """The new texts, if nothing in the window looks different. Frames inside the page are not judged.

        Elements are compared by how they look and not by their path: a message that is put before
        them gives them all a new path, while the browser keeps them where they were on screen.
        """
        if len(a) != len(b) or self._differs([{}, *a[1:]], [{}, *b[1:]]):
            return ()
        moving = self._moving.get(self.page.url, set())
        before, after = ([seen for path, seen in frame.items() if (0, path) not in moving] for frame in (a[0], b[0]))
        shown, now_shown = _by_look(before), _by_look(after)
        if shown.keys() != now_shown.keys():
            return ()
        for look, old in shown.items():
            new = now_shown[look]
            if len(old) != len(new) or any(_colour_differs(x, y) for x, y in zip(old, new)):
                return ()
        known = {seen[5] for seen in before}
        return tuple(dict.fromkeys(seen[5] for seen in after if seen[5] and seen[5] not in known))

    def _seen_before(self, url: str, start: list[dict], what: tuple, end: list[dict]) -> bool:
        """The same action, from the same state of the page, has already led to the same state."""
        end_url = self.page.url
        seen = any(
            (url, what, end_url) == (u, w, e)
            and self._same(url, start, s) and self._same(end_url, end, n)
            for u, s, w, e, n in self._past
        )
        self._past.append((url, start, what, end_url, end))
        return seen

    def _same(self, url: str, a: list[dict], b: list[dict]) -> bool:
        moving = self._moving.get(url, set())
        return len(a) == len(b) and all(
            (i, path) in moving or x.get(path, "")[:1] == y.get(path, "")[:1]
            for i, (x, y) in enumerate(zip(a, b)) for path in x.keys() | y.keys()
        )

    def _text_for(self, hints: dict, asked: str) -> tuple[str, str]:
        """Personal fields only ever get the persona's fake value."""
        kind = personal_kind(hints)
        if kind is None:
            return asked, ""
        if kind not in self._identity:
            return "", "You have no made-up value for this field, so it was left as it is."
        return self._identity[kind], ""

    def _choose(self, open_list, wanted: str) -> str:
        if open_list is None:
            return "No list is open. Click a list first."
        options = open_list.evaluate("e => [...e.options].map(o => [o.index, o.label, o.disabled])")
        names = [(i, fold(label)) for i, label, disabled in options if not disabled]
        matches = [i for i, name in names if name == fold(wanted)]
        if not matches:
            return f"“{wanted[:60]}” is not in the list."
        open_list.select_option(index=matches[0])
        return ""

    def _wait(self, reacted):
        """Wait for a first reaction, then for the page to stop changing."""
        end = time.monotonic() + RESPONSE_WAIT
        now = self._snapshot()
        while not reacted(now) and time.monotonic() < end:
            self.page.wait_for_timeout(POLL * 1000)
            now = self._snapshot()
        return self._settled(now) if reacted(now) else now

    def _press_second(self, key: str, reacted) -> list[dict]:
        """Space scrolls the page when the control does not use it, and that is no answer."""
        page, place = self.page, self.page.evaluate("[scrollX, scrollY]")
        page.keyboard.press(key)
        now = self._wait(reacted)
        if self.page is page and page.evaluate("[scrollX, scrollY]") != place:
            page.evaluate("([x, y]) => scrollTo({left: x, top: y, behavior: 'instant'})", place)
            now = self._settled()
        return now

    def _settled(self, now: list[dict] | None = None) -> list[dict]:
        """The page once it has stopped changing."""
        now = now or self._snapshot()
        end = time.monotonic() + SETTLE_WAIT
        while time.monotonic() < end:
            self.page.wait_for_timeout(POLL * 1000)
            previous, now = now, self._snapshot()
            if not self._differs(previous, now):
                break
        return now

    def _snapshot(self) -> list[dict]:
        """For each frame, what can be seen of every visible element, by its path in the page."""
        for _ in range(20):
            try:
                self.page.wait_for_load_state("domcontentloaded", timeout=5000)
                return [f.evaluate(SNAPSHOT_JS) for f in self.page.frames]
            except Error:  # navigating: the document was replaced while being read
                self.page.wait_for_timeout(POLL * 1000)
        return []

    def _back(self):
        if self.page.evaluate("navigation.canGoBack"):
            self.page.go_back()
        elif len(self._pages) > 1:
            self.page.close()  # its close event returns us to the page that opened it

    def _add_page(self, page: Page):
        self._pages.append(page)
        page.on("dialog", self._answer_dialog)
        page.on("pageerror", self._note_script_error)
        page.on("close", self._remove_page)

    def _remove_page(self, page: Page):
        if page in self._pages and len(self._pages) > 1:
            self._pages.remove(page)

    def _answer_dialog(self, dialog):
        if dialog.type != "beforeunload":
            self._dialogs.append(dialog.message)
        dialog.accept()

    def _guard(self, route):
        """Stop the page itself from going to another site. Its images and scripts may."""
        request = route.request
        if request.is_navigation_request() and origin(request.url) != self._origin:
            try:
                top_level = request.frame.parent_frame is None
            except Error:  # a new tab has no frame yet
                top_level = True
            if top_level:
                self._blocked = request.url
                route.abort()
                return
        route.continue_()

    def _leave_other_sites(self):
        """Undo what the guard cannot stop: server redirects and tabs left empty by it."""
        while len(self._pages) > 1 and origin(self.page.url) != self._origin:
            if self.page.url.startswith("http"):
                self._blocked = self.page.url
            self.page.close()
        if origin(self.page.url) != self._origin:
            self._blocked = self._blocked or self.page.url
            self.page.goto(self._last_url)


def _element_differs(a: list | None, b: list | None) -> bool:
    if a is None or b is None:
        return True
    return a[0] != b[0] or _colour_differs(a, b)


def _colour_differs(a: list, b: list) -> bool:
    (focused, colour, marks), (now_focused, new_colour, new_marks) = a[1:4], b[1:4]
    return colour != new_colour and (not (focused or now_focused) or marks != new_marks)


def _by_look(elements: list[list]) -> dict[str, list]:
    """The elements that are in sight, grouped by what they look like apart from their colour."""
    looks = {}
    for seen in elements:
        if seen[4]:
            looks.setdefault(seen[4], []).append(seen)
    return looks


def _address(url: str) -> str:
    return url.split("#")[0]


def _with_colours(shapes: list[dict], colours: list[dict]) -> list[dict]:
    """The first snapshot with the colours of the second, taken once the pointer has arrived."""
    return [
        {path: [seen[0], *now.get(path, seen)[1:4], *seen[4:]] for path, seen in frame.items()}
        for frame, now in zip(shapes, colours)
    ]
