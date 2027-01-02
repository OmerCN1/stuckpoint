"""Asks the model. Every provider here takes OpenAI's request format."""
import base64
import io
import re
import threading

import httpx
from PIL import Image, ImageDraw

from stuckpoint.actions import REPLY_SCHEMA, InvalidReply, parse_reply
from stuckpoint.config import Settings
from stuckpoint.coordinates import Convention
from stuckpoint.usage import Usage

TIMEOUT = 120
LOCAL_TOKENS = 1200  # Ollama gives a request 4096 tokens in all; a picture and prompt need up to 2800
OUTSIDE_TOKENS = 4000  # these models think first, and that counts too
MORE_TOKENS = 16000  # for those that may think longer; only what is used is charged
THINKS_LONGER = ("openai", "anthropic", "openrouter")
LIMIT_WAITS = (5, 15, 40, 60)  # seconds, when a minute limit comes without a time to wait
LONG_WAIT = 120  # being told to wait longer than this means the day's limit
PAUSES = (2, 8)  # after server trouble
NO_CREDIT = re.compile(r"insufficient_quota|credit balance is too low|insufficient credits", re.IGNORECASE)
NO_FORMAT = re.compile(r"response_format|json_schema|structured outputs?", re.IGNORECASE)


class ModelError(Exception):
    """The model gave no usable answer."""


class ModelStop(ModelError):
    """Asking again will not help. The run ends, and neither the site nor the persona is to blame."""


class QuotaReached(ModelStop):
    pass


class KeyRefused(ModelStop):
    pass


class NoCredit(ModelStop):
    pass


class ModelRefused(ModelStop):
    """The provider does not know the model, or the model cannot do what is needed."""


class ModelClient:
    def __init__(
        self, settings: Settings, transport: httpx.BaseTransport | None = None,
        usage: Usage | None = None, wait=None,
    ):
        self.settings = settings
        self._usage = usage or Usage()
        self._closed = threading.Event()
        self._wait = wait or self._closed.wait  # closing the client ends a wait
        headers = {"Authorization": f"Bearer {settings.api_key}"} if settings.api_key else {}
        self._http = httpx.Client(
            headers=headers, timeout=TIMEOUT, transport=transport,
            trust_env=not settings.local_server,  # never send a local request through a proxy
        )

    @property
    def convention(self) -> Convention:
        return self.settings.convention

    def ask(self, system: str, user: str, picture: bytes, schema: dict = REPLY_SCHEMA) -> str:
        body = self._body(system, user, picture, schema)
        pauses = (0,) if self.settings.local_server else PAUSES
        limited = failed = 0
        while True:
            try:
                return self._send(body)
            except _Limited as e:
                if e.daily:
                    raise QuotaReached("The model’s daily limit is used up. You can carry on tomorrow.") from e
                if limited == len(LIMIT_WAITS):
                    raise QuotaReached("The model’s per-minute limit did not clear for a long time. Try again later.") from e
                self._pause(max(e.seconds, 0) or LIMIT_WAITS[limited])
                limited += 1
            except _Retryable as e:
                if failed == len(pauses):
                    raise ModelError(str(e)) from e
                self._pause(pauses[failed])
                failed += 1

    def check(self) -> tuple[bool, str]:
        """One small request: does the key work, and does the model point where we think it does?"""
        x, y = 800, 200
        convention = self.convention.at(400, 400)
        works = "The key works" if self.settings.api_key else "The model answers"
        image = Image.new("RGB", (400, 400), "white")
        ImageDraw.Draw(image).rectangle((290, 60, 350, 100), fill="red")
        out = io.BytesIO()
        image.save(out, "PNG")
        system = f"Answer only with JSON. {convention.rule}"
        user = "Click the middle of the red box. Use action click."
        try:
            reply = self._send(self._body(system, user, out.getvalue(), convention.schema))
            action = parse_reply(convention.to_xy(reply))
        except _Limited as e:
            raise QuotaReached(f"{works}, but the model’s {'daily' if e.daily else 'per-minute'} limit is used up.") from e
        except _Retryable as e:
            raise ModelError(f"The model did not answer: {e}") from e
        except InvalidReply:
            return False, f"{works}, but the model did not answer in the expected format."
        if abs(action.x - x) <= 100 and abs(action.y - y) <= 100:
            return True, "The connection works. The model pointed at the right place in a small test picture."
        if abs(action.x - y) <= 100 and abs(action.y - x) <= 100:
            return False, f"{works}, but the model’s positions are swapped. Do not start a run until this is fixed."
        return False, f"{works}, but the model pointed at the wrong place in the test picture. It would press the wrong things on your site."

    def close(self):
        """Also ends a request that is still running, so a stopped run frees the model."""
        self._closed.set()
        self._http.close()

    def _pause(self, seconds: float):
        if seconds > 0:
            self._wait(seconds)

    def _body(self, system: str, user: str, picture: bytes, schema: dict) -> dict:
        image = "data:image/png;base64," + base64.b64encode(picture).decode()
        provider = self.settings.provider
        body = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": [
                    {"type": "text", "text": user},
                    {"type": "image_url", "image_url": {
                        "url": image, **({"detail": "high"} if provider == "openai" else {}),  # small print matters
                    }},
                ]},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": schema},
            },
        }
        if provider == "openrouter":  # only companies that keep to the answer format
            body["provider"] = {"require_parameters": True}
        # OpenAI's newer models refuse max_tokens.
        body["max_completion_tokens" if provider == "openai" else "max_tokens"] = (
            LOCAL_TOKENS if provider == "ollama" and self.settings.local_server
            else MORE_TOKENS if provider in THINKS_LONGER else OUTSIDE_TOKENS
        )
        return body

    def _send(self, body: dict) -> str:
        preset = self.settings.preset
        if preset:
            self._pause(self._usage.reserve(self.settings.model, preset.per_minute))
        if self._closed.is_set():
            raise ModelError("the run was stopped")
        if preset:
            self._usage.count(self.settings.model)
        try:
            response = self._http.post(f"{self.settings.base_url}/chat/completions", json=body)
        except httpx.TimeoutException as e:
            raise _Retryable(f"no answer in {TIMEOUT} seconds") from e
        except httpx.HTTPError as e:
            raise _Retryable(f"could not reach the model: {e}") from e
        if response.status_code != 200:
            text = response.text
            if self.settings.api_key:
                text = text.replace(self.settings.api_key, "***")
            message = f"HTTP {response.status_code}: {text[:300]}"
            if response.status_code == 402 or NO_CREDIT.search(text):
                raise NoCredit("The provider says that your account has no credit left.")
            if response.status_code == 429:
                raise _limited(response)
            if response.status_code >= 500:
                raise _Retryable(message)
            if response.status_code in (401, 403) or "api key" in text.lower():
                raise KeyRefused(
                    f"The model’s provider refused the key (HTTP {response.status_code}). "
                    "Check that you pasted it correctly and that it is still valid."
                )
            if response.status_code == 404:
                raise ModelRefused(f"The model was not found. Check its name and address. {message}")
            if response.status_code == 400 and NO_FORMAT.search(text):
                raise ModelRefused(
                    "This model cannot be held to a fixed answer format (structured outputs), "
                    f"which Stuckpoint needs. Choose another model. {message}"
                )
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


class _Limited(Exception):
    def __init__(self, seconds: float, daily: bool):
        super().__init__("too many requests")
        self.seconds, self.daily = seconds, daily


def _limited(response: httpx.Response) -> _Limited:
    """Google names the limit that was hit, and how long to wait, inside the error."""
    header = response.headers.get("retry-after", "")
    delays = [float(header)] if re.fullmatch(r"\d+(\.\d+)?", header) else []
    delays += [float(s) for s in re.findall(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', response.text)]
    seconds = max(delays, default=0)
    daily = bool(re.search(r"per ?day|daily", response.text, re.IGNORECASE)) or seconds > LONG_WAIT
    return _Limited(seconds, daily)
