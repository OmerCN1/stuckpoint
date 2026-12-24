"""The three small sites, each with a clean and a faulty version."""
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITES = Path(__file__).parent / "sites"
VERSIONS = ("faulty", "clean")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}


@dataclass(frozen=True)
class Site:
    name: str
    task: str
    sign: str


ALL = (
    Site("shop", "1 adet yeşil defter satın al", "Siparişiniz alındı"),
    Site("event", "Fotoğraf atölyesine kaydol", "Kaydın tamamlandı"),
    Site("appointment", "Diş kontrolü için salı 10.00’a randevu al", "Randevun oluşturuldu"),
)


def find(path: str) -> Path | None:
    """/shop/clean/x is looked up in the clean version first, then in what both versions share."""
    parts = path.split("?")[0].strip("/").split("/")
    if len(parts) != 3 or parts[0] not in {s.name for s in ALL} or parts[1] not in VERSIONS:
        return None
    site, version, name = parts
    for file in (SITES / site / version / name, SITES / site / "common" / name, SITES / name):
        if name not in ("", ".", "..") and file.is_file():
            return file
    return None


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        file = find(self.path)
        self.send_response(200 if file else 404)
        self.send_header("Content-Type", TYPES[file.suffix] if file else "text/plain")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(file.read_bytes() if file else b"")

    def log_message(self, *args):
        pass


class SiteServer:
    def __enter__(self):
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self._server.shutdown()
        self._server.server_close()

    def url(self, site: Site, version: str) -> str:
        return f"http://127.0.0.1:{self._server.server_port}/{site.name}/{version}/index.html"
