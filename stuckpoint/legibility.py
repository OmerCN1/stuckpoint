"""Finds text on screen that is small or pale, from the page itself. No model is asked."""
from playwright.sync_api import Error, Page

SMALL_PX = 12  # the size below which Lighthouse calls text hard to read
CONTRAST = 4.5  # WCAG 2 AA
LARGE_CONTRAST = 3  # the same, for text of 24 px, or 18.66 px in bold
MOST = 20  # texts kept for one picture
MOST_FINE = 200

# Text over a picture or a gradient, faded text and disabled controls are not reported: their contrast
# cannot be told from the styles, or is allowed to be low. Text of another frame is not looked at.
# Such text goes to "doubtful" instead, as does small or pale text inside fields. A complaint about
# text cannot be called unfounded while any of it is on screen.
JS = """([SMALL_PX, CONTRAST, LARGE_CONTRAST, MOST, MOST_FINE]) => {
  const canvas = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
  const rgba = colour => {
    canvas.clearRect(0, 0, 1, 1);
    canvas.fillStyle = colour;
    canvas.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const over = (top, below) => [0, 1, 2].map(i => top[i] * top[3] + below[i] * (1 - top[3]));
  const light = c => {
    const [r, g, b] = c.map(v => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const up = e => e.parentElement || (e.getRootNode() instanceof ShadowRoot ? e.getRootNode().host : null);
  // What is painted behind the text, or null if the styles do not tell.
  const behind = e => {
    const layers = [];
    for (let n = e; n; n = up(n)) {
      const s = getComputedStyle(n);
      if (s.backgroundImage !== 'none' || s.opacity !== '1' || s.filter !== 'none' || s.mixBlendMode !== 'normal')
        return null;
      const c = rgba(s.backgroundColor);
      if (c[3] > 0) layers.push(c);
      if (c[3] === 1) break;
    }
    return layers.reduceRight((below, top) => over(top, below), [255, 255, 255]);
  };
  const zoom = visualViewport.scale, found = [], doubtful = [], fine = [];
  const shown = text => /[\\p{L}\\p{N}]/u.test(text);
  const onTop = (e, x, y) => {
    let top = document.elementFromPoint(x, y);  // null outside the window
    while (top?.shadowRoot?.elementFromPoint(x, y) && top.shadowRoot.elementFromPoint(x, y) !== top)
      top = top.shadowRoot.elementFromPoint(x, y);
    return top === e;
  };
  const measure = (e, s) => {
    const px = parseFloat(s.fontSize) * zoom, back = behind(e), ink = rgba(s.color);
    let contrast = null;
    if (back) {
      const [a, b] = [light(over(ink, back)), light(back)];
      contrast = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    }
    const large = px >= 24 || (px >= 18.66 && parseInt(s.fontWeight) >= 700);
    return {px, contrast, small: px < SMALL_PX, pale: contrast !== null && contrast < (large ? LARGE_CONTRAST : CONTRAST)};
  };
  const look = (e, node) => {
    const text = node.data.trim().replace(/\\s+/g, ' ');
    if (!shown(text)) return;
    const range = document.createRange();
    range.selectNodeContents(node);
    const r = [...range.getClientRects()].find(r => r.width > 1 && r.height > 1);
    if (!r) return;
    const x = r.x + r.width / 2, y = r.y + r.height / 2;
    if (!onTop(e, x, y)) return;
    const s = getComputedStyle(e);
    if (s.visibility !== 'visible') return;
    const {px, contrast, small, pale} = measure(e, s);
    const disabled = e.closest(':disabled,[aria-disabled=true]');
    // An SVG paints its text with "fill", which is not looked at.
    if (contrast === null || e instanceof SVGElement || disabled && (small || pale)) doubtful.push(text.slice(0, 80));
    const spot = {x: Math.round(x / visualViewport.width * 1000), y: Math.round(y / visualViewport.height * 1000)};
    if (!pale && !small && contrast !== null && !(e instanceof SVGElement)) fine.push({text: text.slice(0, 80), ...spot});
    if (disabled || !pale && !small) return;
    found.push({
      text: text.slice(0, 80), small, pale, px: Math.round(px * 10) / 10,
      contrast: contrast === null ? null : Math.floor(contrast * 10) / 10, ...spot,
    });
  };
  // What a field or an <input> button shows is no text of the page, and the inside of a frame is not reached.
  const lookInside = e => {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (r.width <= 1 || r.height <= 1 || s.visibility !== 'visible') return;
    if (e.matches('iframe,frame,object,embed')) {
      if (r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth) doubtful.push('a frame');
      return;
    }
    if (!onTop(e, r.x + r.width / 2, r.y + r.height / 2)) return;
    const text = (e.matches('select') ? e.selectedOptions[0]?.text : e.value) || '', shows = text || e.placeholder || '';
    if (!shown(shows)) return;
    const {contrast, small, pale} = measure(e, text ? s : getComputedStyle(e, '::placeholder'));
    if (contrast === null || small || pale) doubtful.push(shows.trim().slice(0, 80));
  };
  const INSIDE = 'iframe,frame,object,embed,select,textarea,'
    + 'input:not([type=hidden],[type=checkbox],[type=radio],[type=range],[type=color],[type=file],[type=image],[type=password])';
  const walk = root => {
    for (const e of root.children) {
      if (e.matches(INSIDE)) lookInside(e);
      for (const n of e.childNodes) if (n.nodeType === 3 && n.data.trim()) look(e, n);
      if (e.shadowRoot) walk(e.shadowRoot);
      walk(e);
    }
  };
  if (document.body) walk(document.body);
  return {
    hard: found.sort((a, b) => (a.contrast ?? 21) - (b.contrast ?? 21)).slice(0, MOST),
    doubtful: [...new Set(doubtful)].slice(0, MOST),
    fine: fine.slice(0, MOST_FINE),
  };
}"""


def check_text(page: Page) -> dict | None:
    """The text now on screen. None if the page could not be read.

    hard: the small or pale texts, palest first. doubtful: texts that could not be judged.
    fine: the texts that are neither small nor pale.
    """
    try:
        return page.evaluate(JS, [SMALL_PX, CONTRAST, LARGE_CONTRAST, MOST, MOST_FINE])
    except Error:  # the page was being replaced
        return None
