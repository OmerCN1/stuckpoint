"""The ready personas and the user's own, which live in a local file."""
import json
import math
import os
import re
import secrets
import threading
from pathlib import Path

from stuckpoint.browser import SIZES
from stuckpoint.folder import DATA, shown
from stuckpoint.personas import EXPERIENCE, PERSONAS, Persona, make_persona
from stuckpoint.text import fold

PERSONAS_FILE = DATA / "personas.local.json"
FIELDS = ("name", "age", "description", "experience", "blur", "step_limit", "size", "mouse")
NAME = re.compile(r"[^\W\d_]+(?:[ \-’'][^\W\d_]+)*")


class PersonaError(ValueError):
    """The text is for the user."""


class PersonaStore:
    def __init__(self, path: Path = PERSONAS_FILE):
        self._path = path
        self._lock = threading.Lock()

    def all(self) -> list[Persona]:
        return [*PERSONAS, *self._own()]

    def get(self, persona_id: str) -> Persona | None:
        return next((p for p in self.all() if p.id == persona_id), None)

    def save(self, data: dict, persona_id: str | None = None) -> Persona:
        """Add a persona, or change the one with this id."""
        with self._lock:
            own = self._own()
            if persona_id is not None:
                self._must_be_own(persona_id, own)
            new_id = persona_id or f"p-{secrets.token_hex(4)}"
            persona = _checked(data, new_id)
            if any(fold(p.name) == fold(persona.name) for p in [*PERSONAS, *own] if p.id != new_id):
                raise PersonaError(f"There is already a persona named “{persona.name}”. Choose another name.")
            if persona_id:
                own = [persona if p.id == persona_id else p for p in own]
            else:
                own.append(persona)
            self._write(own)
            return persona

    def delete(self, persona_id: str):
        with self._lock:
            own = self._own()
            self._must_be_own(persona_id, own)
            self._write([p for p in own if p.id != persona_id])

    def _must_be_own(self, persona_id: str, own: list[Persona]):
        if any(p.id == persona_id for p in PERSONAS):
            raise PersonaError("This persona is built in and cannot be changed or deleted. Copy it and change the copy.")
        if all(p.id != persona_id for p in own):
            raise PersonaError("This persona was not found. It may have been deleted.")

    def _own(self) -> list[Persona]:
        if not self._path.exists():
            return []
        try:
            entries = json.loads(self._path.read_text(encoding="utf-8"))
            return [_checked(e, e["id"]) for e in entries]
        except PersonaError as e:
            raise PersonaError(f"{shown(self._path)} holds a persona that is not valid: {e}") from e
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise PersonaError(f"{shown(self._path)} could not be read. Repair the file or move it somewhere else.") from e

    def _write(self, own: list[Persona]):
        entries = [{"id": p.id, **{f: getattr(p, f) for f in FIELDS}} for p in own]
        draft = self._path.with_name(self._path.name + ".new")
        draft.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(draft, self._path)


def _checked(data: dict, persona_id: str) -> Persona:
    if not isinstance(persona_id, str) or not re.fullmatch(r"p-[0-9a-f]{8}", persona_id):
        raise PersonaError("The persona’s id is not valid.")
    text = {k: " ".join(v.split()) if isinstance(v := data.get(k), str) else "" for k in ("name", "description")}
    if not 2 <= len(text["name"]) <= 30 or not NAME.fullmatch(text["name"]):
        raise PersonaError("The name must have 2 to 30 letters and nothing but letters.")
    if len(text["description"]) > 200:
        raise PersonaError("The short description can have 200 characters at most.")
    if data.get("experience") not in EXPERIENCE:
        raise PersonaError("Experience with technology can be low, medium or high.")
    blur = data.get("blur")
    if type(blur) not in (int, float) or not math.isfinite(blur) or not 0 <= blur <= 6:
        raise PersonaError("Blur must be between 0 and 6.")
    if data.get("size") is not None and data["size"] not in SIZES:
        raise PersonaError("The screen can be laptop, tablet or phone.")
    if type(data.get("mouse", True)) is not bool:  # files from before this choice do not have it
        raise PersonaError("Using a mouse can be yes or no.")
    return make_persona(
        id=persona_id, name=text["name"], description=text["description"],
        age=_whole(data.get("age"), 5, 110, "Age"),
        experience=data["experience"], blur=blur,
        step_limit=_whole(data.get("step_limit"), 3, 30, "The step limit"), size=data.get("size"),
        mouse=data.get("mouse", True),
    )


def _whole(value, low: int, high: int, name: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise PersonaError(f"{name} must be a whole number from {low} to {high}.")
    return value
