"""`stuckpoint` starts the local screen, `stuckpoint run` tries a task without it."""
import argparse
import logging
import sys
import threading
import webbrowser
from importlib.metadata import version

import uvicorn

from stuckpoint import terminal
from stuckpoint.browser import DownloadError, get_browser
from stuckpoint.folder import DATA, RUNS_FOLDER, shown
from stuckpoint.web import create_app


def main():
    parser = argparse.ArgumentParser(
        prog="stuckpoint", description="Lets synthetic personas try your site. Without a command, it opens the screen.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('stuckpoint')}")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="do not open the screen by itself")
    terminal.add_command(parser.add_subparsers(dest="command", metavar="COMMAND"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if args.command == "run":
        for stream in (sys.stdout, sys.stderr):  # Windows may pick an encoding without the site's letters
            stream.reconfigure(encoding="utf-8")
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        get_browser()
    except (DownloadError, KeyboardInterrupt) as e:
        stopped = isinstance(e, KeyboardInterrupt)
        why = "Stopped while the browser was being prepared." if stopped else str(e)
        code = terminal.INTERRUPTED if stopped else terminal.UNFINISHED
        if args.command == "run":
            raise SystemExit(terminal.not_started(args, why, code)) from None
        print(why, file=sys.stderr)
        raise SystemExit(code) from None
    if args.command == "run":
        raise SystemExit(terminal.run(args))
    address = f"http://127.0.0.1:{args.port}"
    print(f"Stuckpoint: {address}  (press Ctrl+C to stop)")
    print(f"Runs and settings are kept in {shown(DATA.resolve())}")
    if not args.no_browser:
        threading.Timer(1, webbrowser.open, [address]).start()
    uvicorn.run(create_app(RUNS_FOLDER), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
