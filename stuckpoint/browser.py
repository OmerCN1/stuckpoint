"""Drives a real browser: takes screenshots, performs actions, reports what happened."""
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from playwright.sync_api import Browser, Error, Page

from stuckpoint.actions import Action
from stuckpoint.fields import personal_kind
from stuckpoint.text import fold

VIEWPORT = {"width": 1000, "height": 700}
SCROLL_PX = 450
RESPONSE_WAIT = 1.5  # seconds a page gets to start reacting
SETTLE_WAIT = 3.0  # further seconds it gets to stop changing
POLL = 0.15

# What a person could see: structure (text, position, state) and colours apart, because
# focus styles recolour a control without the page having reacted. In a focused control a new
# colour only counts when its class or style attribute changed too.
SNAPSHOT_JS = """() => {
  const shape = [], colours = [], focused = document.activeElement;
  const walk = root => {
    for (const e of root.querySelectorAll('*')) {
      if (e.shadowRoot) walk(e.shadowRoot);
      const r = e.getBoundingClientRect(), s = getComputedStyle(e);
      if (!r.width || !r.height || s.visibility !== 'visible' || s.opacity === '0') continue;
      const text = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data.trim()).join(' ');
      const aria = ['expanded', 'selected', 'checked', 'pressed', 'invalid']
        .map(a => e.getAttribute('aria-' + a));
      shape.push([e.tagName, text, Math.round(r.x), Math.round(r.y), Math.round(r.width),
        Math.round(r.height), e.value ?? '', e.checked ?? '', e.disabled ?? '',
        e.currentSrc ?? '', ...aria].join('|'));
      const inFocus = focused && focused !== document.body && focused.contains(e);
      colours.push([!!inFocus, s.color + s.backgroundColor + s.backgroundImage,
        e.getAttribute('class') + '|' + e.getAttribute('style')]);
    }
  };
  walk(document);
  return {shape: shape.join('\\n'), colours};
}"""

TARGET_JS = """([x, y, selected]) => {
  let e = selected ? document.activeElement : document.elementFromPoint(x, y);
  while (!selected && e?.shadowRoot?.elementFromPoint(x, y) && e.shadowRoot.elementFromPoint(x, y) !== e)
    e = e.shadowRoot.elementFromPoint(x, y);
  while (selected && e?.shadowRoot?.activeElement) e = e.shadowRoot.activeElement;
  if (!e) return null;
  const control = e.closest('a,button,input,select,textarea,label,summary,iframe,[onclick],'
    + '[contenteditable=""],[contenteditable=true],[role=button],[role=link],[role=checkbox],'
    + '[role=radio],[role=tab],[role=menuitem],[role=option],[role=switch]');
  const interactive = !!control || getComputedStyle(e).cursor === 'pointer';
  e = control || e;
  const path = [];
  for (let n = e; n;) {
    const parent = n.parentNode;
    path.push(parent?.children ? [...parent.children].indexOf(n) : 0);
    n = parent instanceof ShadowRoot ? parent.host : n.parentElement;
  }
  if (e.tagName === 'IFRAME') path.push('at', Math.round(x / 20), Math.round(y / 20));
  const notText = ['button', 'submit', 'reset', 'image', 'checkbox', 'radio', 'file', 'range', 'color'];
  const editable = !e.disabled && !e.readOnly && (e.isContentEditable || e.tagName === 'TEXTAREA'
    || (e.tagName === 'INPUT' && !notText.includes(e.type)));
  const buttonText = e.tagName === 'INPUT' && !editable ? e.value : '';
  const label = !interactive ? '' : e.getAttribute('aria-label') || e.labels?.[0]?.innerText
    || e.innerText || e.placeholder || (['on', ''].includes(buttonText) ? '' : buttonText)
    || e.title || e.name || e.id || '';
  const options = e.tagName === 'SELECT' && !e.disabled
    ? [...e.options].filter(o => !o.disabled).map(o => o.label.trim()) : [];
  let nearby = e.getAttribute('aria-label') || e.labels?.[0]?.innerText || '';
  if (!nearby && !e.placeholder && e.parentElement?.innerText?.length < 60)
    nearby = e.parentElement.innerText;
  const hints = {type: e.type || 'text', autocomplete: e.getAttribute('autocomplete') || '',
    label: nearby, placeholder: e.placeholder || '', name: e.getAttribute('name') || '', id: e.id || ''};
  return {key: path.join('.'), label: label.trim().replace(/\\s+/g, ' ').slice(0, 80),
    interactive, editable, options, hints};
}"""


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


@dataclass(frozen=True)
class Result:
    """What an action did, as seen by the tool."""

    changed: bool
    target: Target | None = None
    blocked_url: str | None = None
    dialogs: list[str] = field(default_factory=list)
    typed: str = ""  # what really went into the field
    note: str = ""  # why nothing was done, for the persona


def origin(url: str) -> tuple:
    p = urlsplit(url)
    return p.scheme, p.hostname, p.port or {"http": 80, "https": 443}.get(p.scheme)


class BrowserDriver:
    """One persona's browser. It starts clean and stays on the origin it was given."""

    def __init__(self, browser: Browser, url: str, identity: dict[str, str]):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"Not a web address: {url!r}")
        self._origin = origin(url)
        self._identity = identity
        self._open_list = None
        self._blocked: str | None = None
        self._dialogs: list[str] = []
        self._pages: list[Page] = []
        self._context = browser.new_context(viewport=VIEWPORT, accept_downloads=False)
        try:
            self._context.on("page", self._add_page)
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
        return self.page.screenshot(animations="disabled")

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
        page_before = self.page
        url_before = self.page.url
        before = self._snapshot()
        target, typed, note = None, "", ""
        open_list, self._open_list = self._open_list, None

        if action.kind in ("click", "type"):
            x = min(action.x / 1000 * VIEWPORT["width"], VIEWPORT["width"] - 1)
            y = min(action.y / 1000 * VIEWPORT["height"], VIEWPORT["height"] - 1)
            # Someone who has just clicked a field types without pointing at it again.
            selected = action.kind == "type" and action.x == action.y == 0
            found = self.page.evaluate(TARGET_JS, [x, y, selected])
            hints = found.pop("hints") if found else None
            target = Target(**{**found, "options": tuple(found["options"])}) if found else None
            if not selected:
                self.page.mouse.move(x, y)
                time.sleep(POLL)
                before = [(shape, now[1]) for (shape, _), now in zip(before, self._snapshot())]
            if target and target.options:
                # A real click would open the system's own menu, which no screenshot shows.
                self._open_list = open_list if selected else (
                    self.page.evaluate_handle(LIST_JS, [x, y]).as_element()
                )
                if self._open_list:
                    self._open_list.focus()
            elif not selected:
                self.page.mouse.click(x, y)
            if action.kind == "type" and target and target.editable:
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
        elif action.kind == "scroll_down":
            self.page.mouse.wheel(0, SCROLL_PX)
        elif action.kind == "scroll_up":
            self.page.mouse.wheel(0, -SCROLL_PX)
        elif action.kind == "back":
            self._back()

        def reacted(now):
            return bool(
                self._dialogs or self._blocked or self.page is not page_before
                or self.page.url != url_before or _differs(before, now)
            )

        now = self._wait(reacted)
        self._leave_other_sites()
        changed = reacted(now) if not self._blocked else (
            self.page is not page_before or _differs(before, self._snapshot())
        )
        self._last_url = self.page.url
        return Result(changed, target, self._blocked, list(self._dialogs), typed, note)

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
        if reacted(now):
            end = time.monotonic() + SETTLE_WAIT
            while time.monotonic() < end:
                self.page.wait_for_timeout(POLL * 1000)
                previous, now = now, self._snapshot()
                if not _differs(previous, now):
                    break
        return now

    def _snapshot(self) -> list[tuple]:
        """One (shape, colours) pair per frame."""
        for _ in range(20):
            try:
                self.page.wait_for_load_state("domcontentloaded", timeout=5000)
                shots = [f.evaluate(SNAPSHOT_JS) for f in self.page.frames]
                return [(s["shape"], s["colours"]) for s in shots]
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


def _differs(a: list[tuple], b: list[tuple]) -> bool:
    if [shape for shape, _ in a] != [shape for shape, _ in b]:
        return True
    return any(
        colour != new_colour and (not (focused or now_focused) or marks != new_marks)
        for (_, before), (_, after) in zip(a, b)
        for (focused, colour, marks), (now_focused, new_colour, new_marks) in zip(before, after)
    )
