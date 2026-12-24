"""Asks the model. Ollama, Gemini and OpenAI all take the same request format."""
import base64

import httpx

from stuckpoint.actions import REPLY_SCHEMA
from stuckpoint.config import Settings

TIMEOUT = 120
MAX_TOKENS = 1200  # Ollama gives a request 4096 tokens in all; a picture and prompt need up to 2800
ATTEMPTS = 2


class ModelError(Exception):
    """The model gave no usable answer."""


class ModelClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        headers = {"Authorization": f"Bearer {settings.api_key}"} if settings.api_key else {}
        self._http = httpx.Client(
            headers=headers, timeout=TIMEOUT, transport=transport,
            trust_env=not settings.local_server,  # never send a local request through a proxy
        )

    def ask(self, system: str, user: str, picture: bytes, schema: dict = REPLY_SCHEMA) -> str:
        body = self._body(system, user, picture, schema)
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self._send(body)
            except _Retryable as e:
                if attempt == ATTEMPTS:
                    raise ModelError(str(e)) from e
        raise AssertionError("unreachable")

    def close(self):
        """Also ends a request that is still running, so a stopped run frees the model."""
        self._http.close()

    def _body(self, system: str, user: str, picture: bytes, schema: dict) -> dict:
        image = "data:image/png;base64," + base64.b64encode(picture).decode()
        body = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": [
                    {"type": "text", "text": user},
                    {"type": "image_url", "image_url": {"url": image}},
                ]},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": schema},
            },
        }
        # OpenAI's newer models refuse max_tokens.
        body["max_completion_tokens" if self.settings.provider == "openai" else "max_tokens"] = MAX_TOKENS
        return body

    def _send(self, body: dict) -> str:
        try:
            response = self._http.post(f"{self.settings.base_url}/chat/completions", json=body)
        except httpx.TimeoutException as e:
            raise _Retryable(f"no answer in {TIMEOUT} seconds") from e
        except httpx.HTTPError as e:
            raise _Retryable(f"could not reach the model: {e}") from e
        if response.status_code != 200:
            detail = response.text[:300]
            if self.settings.api_key:
                detail = detail.replace(self.settings.api_key, "***")
            message = f"HTTP {response.status_code}: {detail}"
            if response.status_code == 429 or response.status_code >= 500:
                raise _Retryable(message)
            raise ModelError(message)
        try:
            choice = response.json()["choices"][0]
            content = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise _Retryable("the answer has an unknown format") from e
        if not isinstance(content, str) or not content.strip():
            cut_off = choice.get("finish_reason") == "length"
            raise _Retryable("the answer was cut off" if cut_off else "the answer is empty")
        return content


def list_models(base_url: str) -> list[str] | None:
    """Ollama's installed models that can read pictures, or None if it is not running."""
    try:
        with httpx.Client(timeout=5, trust_env=False) as http:
            answer = http.get(base_url.removesuffix("/v1") + "/api/tags")
            answer.raise_for_status()
            return [
                m["name"] for m in answer.json()["models"]
                if "vision" in m.get("capabilities", ["vision"])
            ]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


class _Retryable(Exception):
    pass
