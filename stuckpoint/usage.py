"""Spaces out requests to a model and counts them per day, as Google's limits do."""
import json
import os
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from stuckpoint.folder import DATA

USAGE_FILE = DATA / "model-usage.local.json"
GOOGLE_DAY = ZoneInfo("America/Los_Angeles")  # daily limits start again at midnight there


class Usage:
    """One for the whole server: the limits belong to the account, not to a run."""

    def __init__(self, path: Path = USAGE_FILE, clock: Callable[[], float] = time.time):
        self._path, self._clock = path, clock
        self._lock = threading.Lock()
        self._next: dict[str, float] = {}

    def reserve(self, model: str, per_minute: int) -> float:
        """Take the next free moment for a request and return the seconds until then."""
        with self._lock:
            now = self._clock()
            at = max(now, self._next.get(model, 0))
            self._next[model] = at + 60 / per_minute
            return at - now

    def count(self, model: str):
        with self._lock:
            today = self._today()
            counts = self._read()
            day = counts if counts.get("day") == today else {"day": today, "requests": {}}
            day["requests"][model] = day["requests"].get(model, 0) + 1
            draft = self._path.with_name(self._path.name + ".new")
            draft.write_text(json.dumps(day))
            os.replace(draft, self._path)

    def used(self, model: str) -> int:
        counts = self._read()
        return counts["requests"].get(model, 0) if counts.get("day") == self._today() else 0

    def _today(self) -> str:
        return datetime.fromtimestamp(self._clock(), GOOGLE_DAY).date().isoformat()

    def _read(self) -> dict:
        try:
            counts = json.loads(self._path.read_text())
            if isinstance(counts["requests"], dict) and isinstance(counts["day"], str):
                return counts
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return {}
