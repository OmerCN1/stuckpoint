"""One finished run as a single HTML file, which opens anywhere without Stuckpoint or the internet."""
import base64
import hashlib
import html
import io
import json
from collections.abc import Callable
from pathlib import Path

from PIL import Image

from stuckpoint.compare import folder_of

SCREEN = Path(__file__).parent / "screen"
QUALITY = 85  # small text stays readable, at a fraction of the size of the PNG

# Only what the report shows goes into a file that is made to be passed on.
RUN = ("id", "url", "task", "sign", "model", "size", "status", "created", "error", "tries", "repeated", "untried")
PERSONA = ("persona", "persona_id", "try", "folder", "description", "blur", "viewport", "step_limit", "outcome", "findings")
STEP = ("number", "kind", "thought", "url", "result", "screenshot", "text", "x", "y")

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="icon" href="{icon}">
<style>{style}</style>
</head>
<body>
<header class="top"><span class="brand"><img src="{icon}" alt="" width="28" height="28">Stuckpoint</span></header>
<main id="view" tabindex="-1"></main>
<noscript><p class="message">This report needs JavaScript. If you see it in a preview, save the file and open it in a browser.</p></noscript>
<script type="application/json" id="saved-report">{data}</script>
<script type="module">{script}</script>
</body>
</html>
"""


def report_file(run: dict, comparison: dict | None, find_picture: Callable[[str, str, str], Path | None]) -> str:
    """`find_picture` takes a run, the folder of a try and a file name, like the address of a picture on the screen."""
    pictures, images = _pictures(_shown_pictures(run, comparison), find_picture)
    data = {"run": _only_shown(run), "comparison": comparison, "pictures": pictures, "images": images}
    style, script = ((SCREEN / name).read_text(encoding="utf-8") for name in ("style.css", "app.js"))
    icon = _data_url("image/svg+xml", (SCREEN / "icon.svg").read_bytes())
    policy = (
        f"default-src 'none'; img-src data:; style-src '{_digest(style)}'; script-src '{_digest(script)}'; "
        "base-uri 'none'; form-action 'none'"
    )
    return PAGE.format(
        policy=policy, title=html.escape(f"{run['task']} - Stuckpoint report"), icon=icon, style=style, script=script,
        # Sites and the model wrote some of this. Without "<" it cannot end the script element.
        data=json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"),
    )


def _only_shown(run: dict) -> dict:
    people = [
        {k: p[k] for k in PERSONA if k in p} | {"steps": [{k: s[k] for k in STEP if k in s} for s in p["steps"]]}
        for p in run["personas"]
    ]
    return {k: run[k] for k in RUN if k in run} | {"personas": people}


def _shown_pictures(run: dict, comparison: dict | None) -> set[tuple[str, str, str]]:
    shown = set()
    for p in run["personas"]:
        if p["steps"]:
            names = [x["screenshot"] for x in (*p["steps"], *p["findings"])] + ["final.png"]
            shown |= {(run["id"], folder_of(p), name) for name in names}
    if comparison:
        for problem in comparison["problems"]:
            for run_id, side in ((comparison["before"], problem["before"]), (run["id"], problem["after"])):
                if side:
                    shown.add((run_id, side["folder"], side["screenshot"]))
    return shown


def _pictures(shown, find_picture) -> tuple[dict[str, int], list[str]]:
    """Where each picture is in the list. A page that did not change gives the same picture many times."""
    pictures, images, known = {}, [], {}
    for where in sorted(shown):
        path = find_picture(*where)
        if not path:
            continue
        content = path.read_bytes()
        if content not in known:
            known[content] = len(images)
            images.append(_data_url("image/webp", _smaller(content)))
        pictures["runs/" + "/".join(where)] = known[content]
    return pictures, images


def _smaller(png: bytes) -> bytes:
    out = io.BytesIO()
    with Image.open(io.BytesIO(png)) as image:
        image.convert("RGB").save(out, "WEBP", quality=QUALITY)
    return out.getvalue()


def _data_url(kind: str, content: bytes) -> str:
    return f"data:{kind};base64,{base64.b64encode(content).decode()}"


def _digest(text: str) -> str:
    return "sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()
