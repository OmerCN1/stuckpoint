"""Start the local screen: `uv run stuckpoint`."""
import argparse
import logging
import threading
import webbrowser
from pathlib import Path

import uvicorn

from stuckpoint.web import create_app


def main():
    parser = argparse.ArgumentParser(prog="stuckpoint", description="Lets synthetic personas try your site.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="do not open the screen by itself")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    address = f"http://127.0.0.1:{args.port}"
    print(f"Stuckpoint: {address}  (press Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1, webbrowser.open, [address]).start()
    uvicorn.run(create_app(Path("runs")), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
