"""Which controls of the site no persona used.

This is no finding. It shows what a run says nothing about: a broken button that nobody pressed
looks the same as a good one.
"""
import re
from dataclasses import dataclass, field

from playwright.sync_api import Error, Page

from stuckpoint.text import fold, page_of

# Names an element by its place in the page. What lies inside a control has a path that ends with the control's.
PATH_JS = r"""
  const pathOf = e => {
    const path = [];
    for (let n = e; n;) {
      const parent = n.parentNode;
      path.push(parent?.children ? [...parent.children].indexOf(n) : 0);
      n = parent instanceof ShadowRoot ? parent.host : n.parentElement;
    }
    return path;
  };
"""

# Every control that can be seen now or after scrolling, in the order of the page.
LOOK_JS = "selector => {" + PATH_JS + r"""
  const whole = document.scrollingElement ?? document.documentElement;
  const up = n => n.parentElement ?? (n.getRootNode() instanceof ShadowRoot ? n.getRootNode().host : null);
  const shown = e => {
    const r = e.getBoundingClientRect();
    if (r.width <= 1 || r.height <= 1 || !e.checkVisibility({opacityProperty: true, visibilityProperty: true})) return false;
    if (r.right + scrollX <= 0 || r.bottom + scrollY <= 0 || r.left + scrollX >= whole.scrollWidth
      || r.top + scrollY >= whole.scrollHeight) return false;
    // Cut off by something that does not scroll, such as a closed accordion.
    for (let n = e; n && getComputedStyle(n).position !== 'fixed';) {
      n = up(n);
      if (!n || n === document.body || n === document.documentElement) break;
      const s = getComputedStyle(n), o = n.getBoundingClientRect();
      if (/hidden|clip/.test(s.overflowX) && (r.right <= o.left + 1 || r.left >= o.right - 1)) return false;
      if (/hidden|clip/.test(s.overflowY) && (r.bottom <= o.top + 1 || r.top >= o.bottom - 1)) return false;
    }
    return true;
  };
  const inSight = e => {
    const r = e.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
    let top = document.elementFromPoint(x, y);  // null outside the window
    while (top?.shadowRoot?.elementFromPoint(x, y) && top.shadowRoot.elementFromPoint(x, y) !== top)
      top = top.shadowRoot.elementFromPoint(x, y);
    for (let n = top; n; n = up(n)) if (n === e) return true;
    return false;
  };
  const all = [];
  const walk = root => { for (const e of root.children) { all.push(e); if (e.shadowRoot) walk(e.shadowRoot); walk(e); } };
  walk(document);
  const pressed = ['button', 'submit', 'reset', 'image'];
  const kindOf = e => {
    if (e.tagName === 'IFRAME') return 'frame';
    if (e.matches('a[href],[role=link]')) return 'link';
    if (e.isContentEditable || ['SELECT', 'TEXTAREA'].includes(e.tagName)) return 'field';
    return e.tagName === 'INPUT' && !pressed.includes(e.type) ? 'field' : 'button';
  };
  const nameOf = (e, kind) => {
    const by = (e.getAttribute('aria-labelledby') ?? '').split(/\s+/).filter(Boolean)
      .map(id => e.getRootNode().getElementById?.(id)?.innerText ?? '').join(' ');
    // The text of a field is what was typed or all its options, not its name.
    const name = by.trim() || e.getAttribute('aria-label') || e.labels?.[0]?.innerText || (kind === 'field' ? '' : e.innerText)
      || e.querySelector('img[alt]')?.alt || e.querySelector('svg title')?.textContent || e.placeholder || e.alt
      || (pressed.includes(e.type) ? e.value : '') || e.title || e.getAttribute('name') || e.id || '';
    return name.trim().replace(/\s+/g, ' ').slice(0, 80);
  };
  const pointer = e => getComputedStyle(e).cursor === 'pointer';
  const controls = [];
  for (const e of all) {
    if (e === document.body || e === document.documentElement || e.tagName === 'LABEL') continue;
    if (e.matches('[role=option]')) continue;  // a choice inside a list, like the options of a select
    if (!e.matches(selector)) {
      // Only the hand shows that it can be pressed. What is inside a control belongs to that control.
      const outer = up(e);
      if (!pointer(e) || (outer && pointer(outer)) || e.closest(selector) || e.querySelector(selector)) continue;
    }
    const spots = [e, ...(e.labels ?? [])].filter(shown);  // a hidden box may have a label that can be seen
    if (!spots.length) continue;
    const kind = kindOf(e), target = kind === 'link' && e.getAttribute('href') ? new URL(e.href, location.href) : null;
    controls.push({
      paths: [e, ...(e.labels ?? [])].map(n => pathOf(n).join('.')), kind, name: nameOf(e, kind),
      href: target && /^https?:$/.test(target.protocol) && e.getAttribute('href') !== '#' ? target.href : '',
      away: !!target && target.protocol !== 'javascript:' && target.origin !== location.origin,
      in_sight: spots.some(inSight), off: e.matches(':disabled,[aria-disabled=true]'),
    });
  }
  return {url: location.href, controls};
}"""


@dataclass
class _Group:
    """Controls of one page with the same name, or the links to one address."""

    page: str
    kind: str
    name: str
    away: bool = False  # the link leaves the site, where no persona can follow it
    count: int = 1  # the most that were there at once
    used: set[int] = field(default_factory=set)  # which of them, counted in the order of the page
    in_sight: bool = False  # at any time
    off: bool = True  # at all times
    numbered: bool = False  # stood next to one whose name differs only in a number, like 19:00 and 20:00


class Coverage:
    """Remembers the controls that one persona had before it, and those it used."""

    def __init__(self):
        self._groups: dict[tuple, _Group] = {}

    def look(self, page: Page, selector: str) -> list[tuple[list[str], tuple, int]]:
        """Note what is on the page now. Gives the paths, the group and the place in it of each control."""
        try:
            found = page.evaluate(LOOK_JS, selector)
        except Error:  # the page was being replaced
            return []
        where, seen, places, names = page_of(found["url"]), {}, [], {}
        for c in found["controls"]:
            key = _key(where, c)
            place = 0 if c["href"] else seen.get(key, 0)
            seen[key] = place + 1
            group = self._groups.setdefault(key, _Group(where, c["kind"], c["name"], c["away"]))
            group.count = max(group.count, place + 1)
            group.in_sight |= c["in_sight"]
            group.off &= c["off"]
            places.append((c["paths"], key, place))
            names.setdefault(_without_numbers(key), set()).add(key)
        for keys in names.values():
            for key in keys:
                self._groups[key].numbered |= len(keys) > 1
        return places

    def use(self, places: list[tuple[list[str], tuple, int]], path: str):
        """A press also reaches whatever lies around the spot."""
        path = path.split(".at.")[0]  # inside a frame the target also holds the spot
        for paths, key, place in places:
            if any(path == p or path.endswith("." + p) for p in paths):
                self._groups[key].used.add(place)

    def saved(self) -> list[dict]:
        return [{**vars(g), "key": list(key), "used": sorted(g.used)} for key, g in self._groups.items()]


def _key(page: str, control: dict) -> tuple:
    """The same link stands on many pages. Any other control may do something else on each."""
    if control["href"]:
        return "", "link", control["href"]
    return page, control["kind"], fold(control["name"])


def _without_numbers(key: tuple) -> tuple:
    page, kind, name = key
    return tuple(key) if kind == "link" and not page else (page, kind, re.sub(r"\d+", "0", name))


def untried(personas: list[dict]) -> dict | None:
    """What none of them used, from their logs. None if a log is from before this was noted."""
    if not personas or any("controls" not in p for p in personas):
        return None
    different = {_without_numbers(g["key"]) for p in personas for g in p["controls"] if g["numbered"]}
    groups: dict[tuple, dict] = {}
    for p in personas:
        for g in p["controls"]:
            # A number that only ever changes is a counter: "Cart (1)" is the button that was "Cart (0)".
            counter = _without_numbers(g["key"])
            key = tuple(g["key"]) if counter in different else counter
            known = groups.setdefault(key, {**g, "used": []})
            known["used"] = sorted({*known["used"], *g["used"]})
            known["count"] = max(known["count"], g["count"])
            known["in_sight"] = known["in_sight"] or g["in_sight"]
            known["off"] = known["off"] and g["off"]
    left = [g for g in groups.values() if len(g["used"]) < g["count"]]
    shown = ("page", "kind", "name", "away", "count", "in_sight", "off")
    return {
        "total": sum(g["count"] for g in groups.values()),
        "used": sum(len(g["used"]) for g in groups.values()),
        "controls": [{**{k: g[k] for k in shown}, "used": len(g["used"])} for g in left],
    }
