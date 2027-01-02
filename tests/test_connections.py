"""Models and keys added on the screen. No provider is called: every answer is written by hand
after the providers' documentation."""
import json
import stat

import httpx
import pytest
from test_model import client

from stuckpoint.config import BASE_URLS, ConfigError, Settings, load_settings
from stuckpoint.connections import PROVIDERS, ConnectionProblem, Connections
from stuckpoint.coordinates import PIXELS, XY, YX, convention_of
from stuckpoint.model import ModelError, ModelRefused, NoCredit, QuotaReached
from stuckpoint.runs import StartError, choose_model

KEY = "test-only-key-0123456789"


@pytest.fixture
def saved(tmp_path):
    return Connections(tmp_path / "models.local.json", tmp_path / "gemini-key.txt")


def answer(x, y):
    return {"choices": [{"message": {"content": json.dumps(
        {"thought": "a", "action": "click", "x": x, "y": y, "text": ""})}}]}


# Keeping models and keys


def test_an_added_model_is_kept_with_its_key_in_a_private_file(saved, tmp_path):
    saved.add("openai", " gpt-6-luna ", key=f" {KEY}\n")
    again = Connections(tmp_path / "models.local.json", tmp_path / "gemini-key.txt")
    found = again.find("openai", "gpt-6-luna")
    assert (found.base_url, found.api_key) == (BASE_URLS["openai"], KEY)
    assert again.chosen == ("openai", "gpt-6-luna") and again.has_key("openai") and not again.has_key("anthropic")
    assert stat.S_IMODE((tmp_path / "models.local.json").stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["models.local.json"]
    assert all(KEY not in repr(s) and not s.api_key for s in again.models())


def test_a_second_model_uses_the_saved_key_and_the_last_one_takes_it_along(saved, tmp_path):
    saved.add("openai", "one", key=KEY)
    saved.add("openai", "two")
    assert saved.find("openai", "two").api_key == KEY
    saved.remove("openai", "one")
    assert saved.find("openai", "one") is None and saved.has_key("openai")
    saved.remove("openai", "two")
    assert saved.chosen is None and KEY not in (tmp_path / "models.local.json").read_text()


def test_a_key_is_only_used_for_the_address_it_was_entered_for(saved):
    saved.add("custom", "m", "https://one.example/v1", KEY)
    saved.add("custom", "m", "https://two.example/v1")
    assert saved.find("custom", "m") == Settings("custom", "m", "https://two.example/v1", "")


def test_the_gemini_key_has_one_place(saved, tmp_path):
    file = tmp_path / "gemini-key.txt"
    file.write_text(f"GEMINI_API_KEY={KEY}")
    saved.add("gemini", "gemini-4-argon")
    assert saved.find("gemini", "gemini-4-argon").api_key == KEY
    with pytest.raises(ConnectionProblem):
        saved.add("gemini", "gemini-4-argon", key="too-short")
    assert KEY in file.read_text()  # a slip does not cost the old key
    saved.add("gemini", "gemini-3.8-flash", key="new-" + KEY)
    assert file.read_text() == f"GEMINI_API_KEY=new-{KEY}\n" and stat.S_IMODE(file.stat().st_mode) == 0o600
    assert KEY not in (tmp_path / "models.local.json").read_text()
    assert [s.model for s in saved.models()] == ["gemini-4-argon"]  # the other one is always offered


@pytest.mark.parametrize("provider, model, address, key, words", [
    ("other", "m", "", KEY, "provider"),
    ("openai", "", "", KEY, "name"),
    ("openai", "two words", "", KEY, "name"),
    ("openai", "m", "", "", "Enter your OpenAI key"),
    ("openai", "m", "", "short", "pasted"),
    ("openai", "m", "", "key with\nlines in it", "pasted"),
    ("custom", "m", "", "", "address"),
    ("custom", "m", "ftp://x/v1", "", "address"),
    ("custom", "m", "https://user:pass@x.example/v1", "", "address"),
    ("custom", "m", "http://x.example:port/v1", "", "address"),
    ("custom", "m", "http://x.example/v1", KEY, "https"),
])
def test_what_cannot_be_used_is_explained_and_not_saved(saved, tmp_path, provider, model, address, key, words):
    with pytest.raises(ConnectionProblem, match=words) as e:
        saved.add(provider, model, address, key)
    assert (not key or key not in str(e.value)) and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("typed", ["http://localhost:1234/v1", " http://localhost:1234/v1/chat/completions/ "])
def test_own_address_may_need_no_key(saved, typed):
    saved.add("custom", "m", typed)
    found = saved.find("custom", "m")
    assert found.base_url == "http://localhost:1234/v1" and not found.leaves_computer


@pytest.mark.parametrize("text", ["{broken", "[]", '{"models": [{"model": 1}], "keys": {}}'])
def test_a_broken_file_is_explained_and_left_alone(saved, tmp_path, text):
    path = tmp_path / "models.local.json"
    path.write_text(text)
    with pytest.raises(ConfigError, match="models.local.json"):
        saved.add("openai", "m", key=KEY)
    assert path.read_text() == text


def test_the_files_are_ignored_by_git():
    assert "models.local.json" in open(".gitignore").read().splitlines()


def test_only_saved_models_can_be_chosen(saved, tmp_path):
    files = tmp_path / "none.toml", tmp_path / "gemini-key.txt"
    with pytest.raises(StartError, match="not set up"):
        choose_model("anthropic", "claude-haiku-5-5", *files)
    saved.add("anthropic", "claude-haiku-5-5", key=KEY)
    assert choose_model("anthropic", "claude-haiku-5-5", *files).api_key == KEY


def test_the_settings_file_takes_the_new_providers_too(tmp_path):
    path = tmp_path / "s.toml"
    path.write_text('provider="custom"\nmodel="m"\nbase_url="http://127.0.0.1:1234/v1"')
    assert load_settings(path, tmp_path / "k").leaves_computer is False
    path.write_text('provider="custom"\nmodel="m"')
    with pytest.raises(ConfigError, match="base_url"):
        load_settings(path, tmp_path / "k")
    path.write_text(f'provider="anthropic"\nmodel="m"\napi_key="{KEY}"')
    assert load_settings(path, tmp_path / "k").base_url == "https://api.anthropic.com/v1"


# What is sent


@pytest.mark.parametrize("provider, url, limit, more", [
    ("openai", "https://api.openai.com/v1/chat/completions", {"max_completion_tokens": 16000}, {}),
    ("anthropic", "https://api.anthropic.com/v1/chat/completions", {"max_tokens": 16000}, {}),
    ("openrouter", "https://openrouter.ai/api/v1/chat/completions", {"max_tokens": 16000},
     {"provider": {"require_parameters": True}}),
])
def test_each_provider_gets_what_it_documents(provider, url, limit, more):
    c, seen = client(Settings(provider, "m", BASE_URLS[provider], KEY), answer(1, 1))
    c.ask("s", "u", b"png")
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == url and seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in seen[0].content.decode()
    image = body["messages"][1]["content"][1]["image_url"]
    assert image.get("detail") == ("high" if provider == "openai" else None)
    assert body["response_format"]["json_schema"]["strict"] is True
    rest = {k: v for k, v in body.items() if k not in ("model", "messages", "response_format")}
    assert rest == {**limit, **more}


def test_a_server_without_a_key_gets_none():
    c, seen = client(Settings("custom", "m", "http://localhost:1234/v1"), answer(1, 1))
    c.ask("s", "u", b"")
    assert "authorization" not in seen[0].headers


@pytest.mark.parametrize("model, convention", [
    ("gpt-6-luna", PIXELS), ("openai/gpt-6-luna", PIXELS), ("claude-haiku-5-5", PIXELS),
    ("anthropic/claude-haiku-5-5", PIXELS), ("o4-mini", PIXELS), ("google/gemini-3.5-flash-lite", YX),
    ("qwen/qwen3-vl-8b-instruct", XY), ("something-else", XY),
])
def test_positions_are_asked_for_the_way_the_model_family_wants_them(model, convention):
    assert convention_of(model) is convention


def test_pixels_are_read_as_parts_of_the_picture():
    phone = PIXELS.at(390, 844)
    assert "390 pixels wide and 844 pixels high" in phone.rule and XY.at(390, 844) is XY
    read = json.loads(phone.to_xy('{"thought":"a","action":"click","x":195,"y":844,"text":""}'))
    assert (read["x"], read["y"], read["thought"]) == (500, 1000, "a")


@pytest.mark.parametrize("reply", [
    "broken", "[]", '{"action":"click"}', '{"action":"click","x":"5","y":5}', '{"action":"click","x":391,"y":5}',
    '{"action":"click","x":-1,"y":5}', '{"action":"click","x":true,"y":5}',
])
def test_a_pixel_that_cannot_be_right_is_never_guessed(reply):
    from stuckpoint.actions import InvalidReply, parse_reply
    with pytest.raises(InvalidReply):
        parse_reply(PIXELS.at(390, 844).to_xy(reply))


# What comes back


@pytest.mark.parametrize("x, y, ok, words", [
    (320, 80, True, "connection works"), (80, 320, False, "swapped"), (200, 200, False, "wrong place"),
    (800, 200, False, "expected format"),  # it counted to 1000 instead of pixels
])
def test_the_connection_check_notices_another_way_of_counting(x, y, ok, words):
    c, seen = client(Settings("openai", "gpt-6-luna", BASE_URLS["openai"], KEY), answer(x, y))
    assert c.check()[0] is ok
    c, seen = client(Settings("openai", "gpt-6-luna", BASE_URLS["openai"], KEY), answer(x, y))
    assert words in c.check()[1] and len(seen) == 1


@pytest.mark.parametrize("status, text, error, words", [
    (429, '{"error":{"code":"insufficient_quota","message":"You exceeded your current quota"}}', NoCredit, "no credit"),
    (400, '{"error":{"message":"Your credit balance is too low to access the API."}}', NoCredit, "no credit"),
    (402, '{"error":{"message":"Insufficient credits"}}', NoCredit, "no credit"),
    (404, '{"error":{"message":"The model `m` does not exist"}}', ModelRefused, "not found"),
    (400, '{"error":{"message":"response_format json_schema is not supported"}}', ModelRefused, "structured outputs"),
])
def test_what_waiting_cannot_mend_stops_at_once(status, text, error, words):
    c, seen = client(Settings("openrouter", "m", BASE_URLS["openrouter"], KEY), httpx.Response(status, text=text + KEY))
    with pytest.raises(error, match=words) as e:
        c.ask("s", "u", b"")
    assert len(seen) == 1 and KEY not in str(e.value) and isinstance(e.value, ModelError)
    assert not isinstance(e.value, QuotaReached)


def test_every_provider_on_the_screen_is_complete():
    assert set(PROVIDERS) == set(BASE_URLS) - {"ollama"}
    assert all(p.models and p.key_page.startswith("https://") for name, p in PROVIDERS.items() if name != "custom")
