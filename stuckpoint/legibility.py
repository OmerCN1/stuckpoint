"""Finds text on screen that is small or pale, from the page itself. No model is asked."""
from playwright.sync_api import Error, Page

SMALL_PX = 12  # the size below which Lighthouse calls text hard to read
CONTRAST = 4.5  # WCAG 2 AA
LARGE_CONTRAST = 3  # the same, for text of 24 px, or 18.66 px in bold
MOST = 20  # texts kept for one picture

# Text over a picture or a gradient, faded text and disabled controls are left out: their contrast
# cannot be told from the styles, or is allowed to be low. Text of another frame is not looked at.
JS = """([SMALL_PX, CONTRAST, LARGE_CONTRAST, MOST]) => {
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
  const zoom = visualViewport.scale, found = [];
  const look = (e, node) => {
    const text = node.data.trim().replace(/\\s+/g, ' ');
    if (!/[\\p{L}\\p{N}]/u.test(text) || e.closest(':disabled,[aria-disabled=true]')) return;
    const range = document.createRange();
    range.selectNodeContents(node);
    const r = [...range.getClientRects()].find(r => r.width > 1 && r.height > 1);
    if (!r) return;
    const x = r.x + r.width / 2, y = r.y + r.height / 2;
    let top = document.elementFromPoint(x, y);  // null outside the window
    while (top?.shadowRoot?.elementFromPoint(x, y) && top.shadowRoot.elementFromPoint(x, y) !== top)
      top = top.shadowRoot.elementFromPoint(x, y);
    if (top !== e) return;
    const s = getComputedStyle(e), px = parseFloat(s.fontSize) * zoom;
    if (s.visibility !== 'visible') return;
    const back = behind(e), ink = rgba(s.color);
    let contrast = null;
    if (back) {
      const [a, b] = [light(over(ink, back)), light(back)];
      contrast = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    }
    const large = px >= 24 || (px >= 18.66 && parseInt(s.fontWeight) >= 700);
    const pale = contrast !== null && contrast < (large ? LARGE_CONTRAST : CONTRAST);
    const small = px < SMALL_PX;
    if (!pale && !small) return;
    found.push({
      text: text.slice(0, 80), small, pale, px: Math.round(px * 10) / 10,
      contrast: contrast === null ? null : Math.floor(contrast * 10) / 10,
      x: Math.round(x / visualViewport.width * 1000), y: Math.round(y / visualViewport.height * 1000),
    });
  };
  const walk = root => {
    for (const e of root.children) {
      for (const n of e.childNodes) if (n.nodeType === 3 && n.data.trim()) look(e, n);
      if (e.shadowRoot) walk(e.shadowRoot);
      walk(e);
    }
  };
  if (document.body) walk(document.body);
  return found.sort((a, b) => (a.contrast ?? 21) - (b.contrast ?? 21)).slice(0, MOST);
}"""


def hard_to_read(page: Page) -> list[dict] | None:
    """The small or pale texts now on screen, palest first. None if the page could not be read."""
    try:
        return page.evaluate(JS, [SMALL_PX, CONTRAST, LARGE_CONTRAST, MOST])
    except Error:  # the page was being replaced
        return None
