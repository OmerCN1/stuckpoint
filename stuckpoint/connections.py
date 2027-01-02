"""Models and keys added on the screen. They stay in one file that only its owner may read.

A key belongs to an address, not to a name: it is never sent anywhere but where it was entered for.
"""
import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from stuckpoint.config import BASE_URLS, GEMINI, ConfigError, Settings, find_key, read_gemini_key
from stuckpoint.folder import shown

CONNECTIONS_NAME = "models.local.json"
MODEL = re.compile(r"[\w.:/@~+-]{1,200}", re.ASCII)
KEY = re.compile(r"[\x21-\x7e]{8,500}")
BAD_KEY = "The key was not pasted in full, or something else was pasted with it."
_lock = threading.Lock()


class ConnectionProblem(ValueError):
    """What was entered cannot be used. The text is for the user and never holds the key."""


@dataclass(frozen=True)
class Provider:
    """`models` are only suggestions: providers bring out new ones all the time, so any name can be typed."""

    name: str
    company: str  # who gets the screenshots
    models: tuple[str, ...] = ()
    key_page: str = ""


# Names and addresses as in the providers' documentation on 2 January 2027.
PROVIDERS = {
    "openai": Provider(
        "OpenAI", "OpenAI", ("gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol"), "https://platform.openai.com/api-keys"),
    "anthropic": Provider(
        "Claude", "Anthropic", ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"),
        "https://platform.claude.com/keys/api-keys"),
    "gemini": Provider("Gemini", "Google", (*GEMINI, "gemini-4-argon"), "https://aistudio.google.com/apikey"),
    "openrouter": Provider(
        "OpenRouter", "OpenRouter and the company that runs the model",
        ("qwen/qwen3-vl-8b-instruct", "qwen/qwen3-vl-32b-instruct"), "https://openrouter.ai/keys"),
    "custom": Provider("Another address", "whoever runs that address"),
}


class Connections:
    def __init__(self, path: Path, gemini_key: Path):
        self._path, self._gemini_key = path, gemini_key

    def models(self) -> list[Settings]:
        """The saved models, without their keys."""
        return [Settings(m["provider"], m["model"], m["base_url"]) for m in self._read()["models"]]

    def find(self, provider: str, model: str) -> Settings | None:
        """A saved model with its key."""
        data = self._read()
        for m in data["models"]:
            if (m["provider"], m["model"]) == (provider, model):
                key = read_gemini_key(self._gemini_key) if provider == "gemini" else data["keys"].get(m["base_url"], "")
                return Settings(provider, model, m["base_url"], key)
        return None

    def has_key(self, provider: str) -> bool:
        if provider == "gemini":
            try:
                return bool(read_gemini_key(self._gemini_key))
            except ConfigError:
                return False
        return BASE_URLS.get(provider) in self._read()["keys"]

    @property
    def chosen(self) -> tuple[str, str] | None:
        """The model that was last used or added on the screen."""
        chosen = self._read()["chosen"]
        return tuple(chosen) if chosen else None

    def choose(self, provider: str, model: str):
        with _lock:
            data = self._read()
            if data["chosen"] != [provider, model]:
                self._write({**data, "chosen": [provider, model]})

    def add(self, provider: str, model: str, address: str = "", key: str = "") -> Settings:
        model, key = model.strip(), key.strip()
        if provider not in PROVIDERS:
            raise ConnectionProblem("Choose a provider from the list.")
        if not MODEL.fullmatch(model):
            raise ConnectionProblem("Enter the model’s name exactly as the provider writes it, without spaces.")
        if key and not KEY.fullmatch(key):
            raise ConnectionProblem(BAD_KEY)
        if key and provider == "gemini":
            try:
                find_key(key, "")
            except ConfigError:
                raise ConnectionProblem(BAD_KEY) from None
        base_url = _address(address) if provider == "custom" else BASE_URLS[provider]
        settings = Settings(provider, model, base_url, key)
        if key and not settings.local_server and not base_url.startswith("https://"):
            raise ConnectionProblem("A key is only sent over https. Use an address that begins with https://.")
        with _lock:
            data = self._read()
            if provider != "custom" and not key and not self.has_key(provider):
                raise ConnectionProblem(f"Enter your {PROVIDERS[provider].name} key.")
            if key and provider == "gemini":  # one place for this key, which may also be filled in by hand
                _write_private(self._gemini_key, f"GEMINI_API_KEY={key}\n")
            elif key:
                data["keys"][base_url] = key
            if not (provider == "gemini" and model in GEMINI):  # those are always offered
                new = {"provider": provider, "model": model, "base_url": base_url}
                data["models"] = [m for m in data["models"] if (m["provider"], m["model"]) != (provider, model)] + [new]
            self._write(_without_unused_keys(data) | {"chosen": [provider, model]})
        return settings

    def remove(self, provider: str, model: str):
        """Also forgets the key, once no saved model needs it."""
        with _lock:
            data = self._read()
            data["models"] = [m for m in data["models"] if (m["provider"], m["model"]) != (provider, model)]
            if data["chosen"] == [provider, model]:
                data["chosen"] = None
            self._write(_without_unused_keys(data))

    def _read(self) -> dict:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            models, keys, chosen = data["models"], data["keys"], data.get("chosen")
            if (
                all(isinstance(m[k], str) for m in models for k in ("provider", "model", "base_url"))
                and all(isinstance(k, str) for k in keys.values())
                and (chosen is None or [type(c) for c in chosen] == [str, str])
            ):
                return {"models": models, "keys": keys, "chosen": chosen}
        except FileNotFoundError:
            return {"models": [], "keys": {}, "chosen": None}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        raise ConfigError(f"{shown(self._path)} could not be read. Delete it and add your models again.")

    def _write(self, data: dict):
        _write_private(self._path, json.dumps(data, indent=2))


def _without_unused_keys(data: dict) -> dict:
    used = {m["base_url"] for m in data["models"]}
    return {**data, "keys": {url: key for url, key in data["keys"].items() if url in used}}


def _address(text: str) -> str:
    """The part before /chat/completions, which people often paste along."""
    text = text.strip().rstrip("/").removesuffix("/chat/completions").rstrip("/")
    try:
        parts = urlsplit(text)
        valid = parts.scheme in ("http", "https") and parts.hostname and not re.search(r"\s", text)
        valid = valid and not (parts.username or parts.password or parts.query or parts.fragment)
        parts.port  # raises if it is not a number
    except ValueError:
        valid = False
    if not valid:
        raise ConnectionProblem("The model’s address is not valid. Example: http://localhost:1234/v1")
    return text


def _write_private(path: Path, text: str):
    """Never readable by others, not even for a moment."""
    draft = path.with_name(path.name + ".new")
    draft.unlink(missing_ok=True)
    with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(draft, path)
