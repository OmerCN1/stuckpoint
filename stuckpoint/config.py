"""Which model to use, and the keys for it. Both come from local files, see folder.py."""
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from stuckpoint.coordinates import XY, YX, Convention, convention_of
from stuckpoint.folder import DATA, shown

SETTINGS_FILE = DATA / "stuckpoint.local.toml"
GEMINI_KEY_FILE = DATA / "gemini-key.txt"
BASE_URLS = {
    "ollama": "http://127.0.0.1:11434/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "custom": "",  # any other server that takes the same requests
}
DEFAULT_MODEL = "qwen3-vl:8b-instruct"
TESTED = {("ollama", "qwen3-vl:8b"), ("ollama", "qwen3-vl:8b-instruct"), ("gemini", "gemini-3.5-flash-lite")}


@dataclass(frozen=True)
class Preset:
    """A model offered on the screen. The limits are what others read in AI Studio on
    25 December 2026 for the free tier. Google does not guarantee them."""

    label: str
    per_minute: int
    per_day: int
    convention: Convention = YX


GEMINI = {
    "gemini-3.5-flash-lite": Preset("Gemini 3.5 Flash-Lite", 15, 500),
    "gemini-3.8-flash": Preset("Gemini 3.8 Flash", 5, 20),
}
OTHER_GEMINI = Preset("Gemini", 5, 20)


class ConfigError(ValueError):
    """The settings file cannot be used as it is."""


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    base_url: str
    api_key: str = field(default="", repr=False)

    @property
    def local_server(self) -> bool:
        return urlsplit(self.base_url).hostname in ("127.0.0.1", "localhost", "::1")

    @property
    def leaves_computer(self) -> bool:
        """Whether screenshots go to another computer. Ollama's cloud models do that too."""
        return not self.local_server or self.model.endswith("cloud")

    @property
    def preset(self) -> Preset | None:
        return GEMINI.get(self.model, OTHER_GEMINI) if self.provider == "gemini" else None

    @property
    def convention(self) -> Convention:
        if self.preset:
            return self.preset.convention
        return XY if self.provider == "ollama" else convention_of(self.model)

    @property
    def tested(self) -> bool:
        return (self.provider, self.model) in TESTED


def read_gemini_key(path: Path = GEMINI_KEY_FILE) -> str:
    """The key, from a file that only its owner may read. The key itself is never in an error."""
    try:
        text = path.read_text(encoding="utf-8-sig")
        os.chmod(path, 0o600)  # an editor may have written it anew with wider permissions
    except FileNotFoundError:
        text = ""
    except (OSError, UnicodeDecodeError) as e:
        raise ConfigError(f"{shown(path)} could not be read.") from e
    return find_key(text, shown(path))


def find_key(text: str, name: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key = line.removeprefix("GEMINI_API_KEY").strip().removeprefix("=").strip().strip("\"'")
            if re.fullmatch(r"[A-Za-z0-9._-]{20,300}", key):
                return key
            break
    raise ConfigError(
        f"The Gemini key is missing or was not pasted in full. In {name}, "
        "paste your key after GEMINI_API_KEY= on the same line and save the file."
    )


def load_settings(path: Path = SETTINGS_FILE, key_file: Path = GEMINI_KEY_FILE) -> Settings:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError as e:
        raise ConfigError(f"{shown(path)} is not valid TOML") from e
    provider = data.get("provider", "ollama")
    if provider not in BASE_URLS:
        raise ConfigError(f"Unknown provider: {provider!r}")
    settings = Settings(
        provider,
        data.get("model", DEFAULT_MODEL if provider == "ollama" else ""),
        data.get("base_url", BASE_URLS[provider]).rstrip("/"),
        data.get("api_key", "") or (read_gemini_key(key_file) if provider == "gemini" else ""),
    )
    if not settings.model:
        raise ConfigError(f"{provider} needs a model name")
    if not settings.base_url:
        raise ConfigError(f"{provider} needs a base_url")
    if provider not in ("ollama", "custom") and not settings.api_key:
        raise ConfigError(f"{provider} needs an api_key")
    if settings.api_key and not settings.local_server and not settings.base_url.startswith("https://"):
        raise ConfigError("An api_key is only sent over https")
    return settings
