"""Which model to use. Read from stuckpoint.local.toml, which Git ignores."""
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

SETTINGS_FILE = Path("stuckpoint.local.toml")
BASE_URLS = {
    "ollama": "http://127.0.0.1:11434/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openai": "https://api.openai.com/v1",
}
DEFAULT_MODEL = "qwen3-vl:8b-instruct"
TESTED = {("ollama", "qwen3-vl:8b"), ("ollama", "qwen3-vl:8b-instruct")}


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
    def tested(self) -> bool:
        return (self.provider, self.model) in TESTED


def load_settings(path: Path = SETTINGS_FILE) -> Settings:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError as e:
        raise ConfigError(f"{path.name} is not valid TOML") from e
    provider = data.get("provider", "ollama")
    if provider not in BASE_URLS:
        raise ConfigError(f"Unknown provider: {provider!r}")
    settings = Settings(
        provider,
        data.get("model", DEFAULT_MODEL if provider == "ollama" else ""),
        data.get("base_url", BASE_URLS[provider]).rstrip("/"),
        data.get("api_key", ""),
    )
    if not settings.model:
        raise ConfigError(f"{provider} needs a model name")
    if provider != "ollama" and not settings.api_key:
        raise ConfigError(f"{provider} needs an api_key")
    if settings.api_key and not settings.local_server and not settings.base_url.startswith("https://"):
        raise ConfigError("An api_key is only sent over https")
    return settings
