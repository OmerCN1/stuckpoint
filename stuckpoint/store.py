"""The ready personas and the user's own, which live in a local file that Git ignores."""
import json
import math
import os
import re
import secrets
import threading
from pathlib import Path

from stuckpoint.browser import SIZES
from stuckpoint.personas import EXPERIENCE, PERSONAS, Persona, make_persona
from stuckpoint.text import fold

PERSONAS_FILE = Path("personas.local.json")
FIELDS = ("name", "age", "description", "experience", "blur", "step_limit", "size")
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
                raise PersonaError(f"“{persona.name}” adında bir kişi zaten var. Başka bir ad yaz.")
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
            raise PersonaError("Bu hazır bir kişi, değiştirilemez ve silinemez. Kopyasını çıkarıp onu değiştir.")
        if all(p.id != persona_id for p in own):
            raise PersonaError("Bu kişi bulunamadı, silinmiş olabilir.")

    def _own(self) -> list[Persona]:
        if not self._path.exists():
            return []
        try:
            entries = json.loads(self._path.read_text(encoding="utf-8"))
            return [_checked(e, e["id"]) for e in entries]
        except PersonaError as e:
            raise PersonaError(f"{self._path.name} içinde geçersiz bir kişi var: {e}") from e
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise PersonaError(f"{self._path.name} okunamadı. Dosyayı düzelt ya da başka yere taşı.") from e

    def _write(self, own: list[Persona]):
        entries = [{"id": p.id, **{f: getattr(p, f) for f in FIELDS}} for p in own]
        draft = self._path.with_name(self._path.name + ".new")
        draft.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(draft, self._path)


def _checked(data: dict, persona_id: str) -> Persona:
    if not isinstance(persona_id, str) or not re.fullmatch(r"p-[0-9a-f]{8}", persona_id):
        raise PersonaError("Kişinin kimliği geçersiz.")
    text = {k: " ".join(v.split()) if isinstance(v := data.get(k), str) else "" for k in ("name", "description")}
    if not 2 <= len(text["name"]) <= 30 or not NAME.fullmatch(text["name"]):
        raise PersonaError("Ad 2 ile 30 harf arasında olmalı ve yalnızca harf içermeli.")
    if len(text["description"]) > 200:
        raise PersonaError("Kısa tanım en çok 200 karakter olabilir.")
    if data.get("experience") not in EXPERIENCE:
        raise PersonaError("Teknoloji deneyimi az, orta ya da çok olabilir.")
    blur = data.get("blur")
    if type(blur) not in (int, float) or not math.isfinite(blur) or not 0 <= blur <= 6:
        raise PersonaError("Bulanıklık 0 ile 6 arasında olmalı.")
    if data.get("size") is not None and data["size"] not in SIZES:
        raise PersonaError("Ekran boyutu laptop, tablet ya da telefon olabilir.")
    return make_persona(
        id=persona_id, name=text["name"], description=text["description"],
        age=_whole(data.get("age"), 5, 110, "Yaş"),
        experience=data["experience"], blur=blur,
        step_limit=_whole(data.get("step_limit"), 3, 30, "Adım hakkı"), size=data.get("size"),
    )


def _whole(value, low: int, high: int, name: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise PersonaError(f"{name} {low} ile {high} arasında bir tam sayı olmalı.")
    return value
