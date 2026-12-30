import json
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from stuckpoint.browser import BrowserDriver, Size

HERE = Path(__file__).parent


class Site:
    """A local site that remembers which paths were requested."""

    def __init__(self):
        self.hits = []
        self.redirect_to = None
        self.changes = {}  # path: (old, new), to repair a page between two runs
        site = self

        class Handler(SimpleHTTPRequestHandler):
            def do_GET(self):
                site.hits.append(self.path)
                if self.path == "/slow":
                    time.sleep(0.8)
                    self.send_response(200)
                    self.end_headers()
                    return
                if self.path == "/redirect-external":
                    self.send_response(302)
                    self.send_header("Location", site.redirect_to)
                    self.end_headers()
                    return
                if self.path in site.changes:
                    page = (HERE / "site" / self.path[1:]).read_text(encoding="utf-8")
                    old, new = site.changes[self.path]
                    assert old in page
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(page.replace(old, new).encode())
                    return
                super().do_GET()

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(Handler, directory=str(HERE / "site"))
        )
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def site():
    s = Site()
    yield s
    s.close()


@pytest.fixture
def other_site():
    s = Site()
    yield s
    s.close()


@pytest.fixture(scope="session")
def chromium():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def open_driver(chromium):
    drivers = []

    def _open(url, identity=None, size=Size(1000, 700), mouse=True):
        driver = BrowserDriver(chromium, url, identity or {}, size, mouse)
        drivers.append(driver)
        return driver

    yield _open
    for d in drivers:
        d.close()


@pytest.fixture
def recording():
    """Return an `ask` function that replays recorded model replies."""

    def _load(name):
        replies = iter(json.loads((HERE / "recordings" / f"{name}.json").read_text())["replies"])
        return lambda screenshot, steps: next(replies)

    return _load
