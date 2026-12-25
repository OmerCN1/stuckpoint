"""The model client against recorded responses.

The Ollama bodies are real. The Gemini and OpenAI ones are not: no key exists yet, so
those tests only check what we send and that the shared response format is read.
"""
import json
import tempfile
from pathlib import Path

import httpx
import pytest

from stuckpoint.config import DEFAULT_MODEL, ConfigError, load_settings
from stuckpoint.model import ModelClient, ModelError
from stuckpoint.usage import Usage

RECORDINGS = Path(__file__).parent / "recordings"
REPLY = json.loads((RECORDINGS / "ollama_reply.json").read_text())
CUT_OFF = json.loads((RECORDINGS / "ollama_cut_off.json").read_text())
KEY = "fake-key-for-tests"


def settings(tmp_path, text=""):
    path = tmp_path / "stuckpoint.local.toml"
    path.write_text(text)
    return load_settings(path, tmp_path / "gemini-key.txt")  # never the real key file


def client(config, *answers):
    """A client whose server gives these answers in turn; also returns the requests seen."""
    queue, seen = list(answers), []

    def handle(request):
        seen.append(request)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

    usage = Usage(Path(tempfile.mkdtemp()) / "usage.json")  # not the real count
    return ModelClient(config, httpx.MockTransport(handle), usage, lambda seconds: None), seen


def test_without_a_file_the_local_model_is_used(tmp_path):
    s = load_settings(tmp_path / "missing.toml")
    assert (s.provider, s.model) == ("ollama", DEFAULT_MODEL)
    assert s.base_url == "http://127.0.0.1:11434/v1"
    assert s.leaves_computer is False and s.tested is True


def test_sends_text_and_screenshot_and_returns_the_reply(tmp_path):
    c, seen = client(settings(tmp_path), REPLY)
    assert json.loads(c.ask("system", "user", b"png"))["action"] == "click"
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "http://127.0.0.1:11434/v1/chat/completions"
    assert body["model"] == DEFAULT_MODEL and body["messages"][0]["content"] == "system"
    text, image = body["messages"][1]["content"]
    assert text["text"] == "user"
    assert image["image_url"]["url"] == "data:image/png;base64,cG5n"
    assert "authorization" not in seen[0].headers


@pytest.mark.parametrize(
    "bad",
    [
        CUT_OFF,
        {},
        {"choices": []},
        {"choices": [{"message": {"content": None}}]},
        {"choices": [{"message": {"content": "  "}}]},
        [],
        httpx.Response(200, text="<html>"),
        httpx.Response(500, text="boom"),
        httpx.ReadTimeout("slow"),
        httpx.ConnectError("refused"),
    ],
)
def test_a_bad_answer_is_retried_once_then_reported(tmp_path, bad):
    c, seen = client(settings(tmp_path), bad, REPLY)
    assert c.ask("s", "u", b"") and len(seen) == 2
    c, seen = client(settings(tmp_path), bad, bad)
    with pytest.raises(ModelError):
        c.ask("s", "u", b"")
    assert len(seen) == 2


def test_a_refused_request_is_not_retried(tmp_path):
    c, seen = client(settings(tmp_path), httpx.Response(404, text="model not found"))
    with pytest.raises(ModelError, match="model not found"):
        c.ask("s", "u", b"")
    assert len(seen) == 1


@pytest.mark.parametrize(
    "provider, url, limit",
    [
        ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "max_tokens"),
        ("openai", "https://api.openai.com/v1/chat/completions", "max_completion_tokens"),
    ],
)
def test_external_providers(tmp_path, provider, url, limit):
    s = settings(tmp_path, f'provider="{provider}"\nmodel="some-model"\napi_key="{KEY}"')
    assert s.leaves_computer is True and s.tested is False
    c, seen = client(s, REPLY)
    c.ask("s", "u", b"")
    assert str(seen[0].url) == url
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert limit in json.loads(seen[0].content)


def test_key_never_shows_up_in_errors_or_printed_settings(tmp_path):
    s = settings(tmp_path, f'provider="openai"\nmodel="m"\napi_key="{KEY}"')
    assert KEY not in repr(s)
    c, _ = client(s, httpx.Response(401, text=f"Incorrect API key: {KEY}"))
    with pytest.raises(ModelError) as e:
        c.ask("s", "u", b"")
    assert KEY not in str(e.value)


@pytest.mark.parametrize(
    "text",
    [
        'provider="other"',
        'provider="gemini"\nmodel="m"',
        f'provider="gemini"\napi_key="{KEY}"',
        f'provider="openai"\nmodel="m"\napi_key="{KEY}"\nbase_url="http://api.example.com/v1"',
        "not toml",
    ],
)
def test_unusable_settings_are_refused(tmp_path, text):
    with pytest.raises(ConfigError):
        settings(tmp_path, text)


@pytest.mark.parametrize(
    "text",
    ['model="qwen3-vl:235b-cloud"', 'base_url="http://192.168.1.5:11434/v1"'],
)
def test_ollama_can_also_send_screenshots_out(tmp_path, text):
    assert settings(tmp_path, text).leaves_computer is True


def test_settings_file_is_ignored_by_git():
    ignored = (Path(__file__).parent.parent / ".gitignore").read_text().splitlines()
    assert "stuckpoint.local.toml" in ignored
