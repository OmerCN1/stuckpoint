"""The Gemini connection. No key exists yet, so every answer here is written by hand after
Google's documented formats; none was recorded from the real service."""
import json
import stat
from datetime import datetime, timezone

import httpx
import pytest

from stuckpoint.config import BASE_URLS, GEMINI, ConfigError, Settings, find_key, read_gemini_key
from stuckpoint.coordinates import XY, YX
from stuckpoint.model import KeyRefused, ModelClient, ModelError, QuotaReached
from stuckpoint.personas import NERMIN, build_prompt
from stuckpoint.usage import Usage

KEY = "test-only-key-0123456789"
LITE, FLASH = "gemini-3.5-flash-lite", "gemini-3.8-flash"
GOOD = {"choices": [{"message": {"content": '{"thought":"a","action":"click","point":[200,800],"text":""}'}}]}


class Clock:
    """Time that only moves when something waits."""

    def __init__(self, start="2026-12-25T12:00:00+00:00"):
        self.now, self.waits = datetime.fromisoformat(start).timestamp(), []

    def __call__(self):
        return self.now

    def wait(self, seconds):
        self.waits.append(round(seconds, 1))
        self.now += seconds


def limit(*, day=False, delay=None, header=None, message="Quota exceeded"):
    quota = "GenerateRequestsPerDayPerProjectPerModel-FreeTier" if day else "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
    details = [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota}]}]
    if delay:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay})
    body = [{"error": {"code": 429, "message": message, "status": "RESOURCE_EXHAUSTED", "details": details}}]
    return httpx.Response(429, json=body, headers={"Retry-After": header} if header else {})


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def usage(tmp_path, clock):
    return Usage(tmp_path / "usage.json", clock)


@pytest.fixture
def connect(usage, clock):
    def _connect(*answers, model=LITE):
        queue, seen = list(answers), []

        def handle(request):
            seen.append(request)
            answer = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(answer, Exception):
                raise answer
            return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

        client = ModelClient(Settings("gemini", model, BASE_URLS["gemini"], KEY),
                             transport=httpx.MockTransport(handle), usage=usage, wait=clock.wait)
        return client, seen

    return _connect


# Key file


def write(tmp_path, text):
    path = tmp_path / "gemini-key.txt"
    path.write_text(text)
    path.chmod(0o644)
    return path


@pytest.mark.parametrize("text", [f"GEMINI_API_KEY={KEY}", f"# not\n\nGEMINI_API_KEY = \"{KEY}\"\n", f"\ufeff{KEY}\n"])
def test_key_is_read_and_the_file_closed_to_others(tmp_path, text):
    path = write(tmp_path, text)
    assert read_gemini_key(path) == KEY
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("text", [None, "", "GEMINI_API_KEY=", "GEMINI_API_KEY=paste it here", "GEMINI_API_KEY=short"])
def test_missing_key_is_explained_with_the_place_to_put_it(tmp_path, text):
    path = tmp_path / "gemini-key.txt" if text is None else write(tmp_path, text)
    with pytest.raises(ConfigError, match="gemini-key.txt") as e:
        read_gemini_key(path)
    assert "short" not in str(e.value) and "paste it here" not in str(e.value)


def test_key_is_ignored_by_git_and_the_example_has_none():
    lines = open(".gitignore").read().splitlines()
    assert "/gemini-key.txt" in lines
    with pytest.raises(ConfigError):
        find_key(open("gemini-key.example.txt").read(), "gemini-key.example.txt")


# Request


def test_request_goes_to_google_with_the_key_in_the_header_only(connect):
    client, seen = connect(GOOD)
    client.ask("s", "u", b"png", client.convention.schema)
    assert str(seen[0].url) == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in seen[0].content.decode() and KEY not in str(seen[0].url)
    assert json.loads(seen[0].content)["model"] == LITE


@pytest.mark.parametrize("status, text", [
    (400, f'{{"error":{{"message":"API key not valid. Please pass a valid API key. {KEY}"}}}}'), (401, KEY), (403, KEY),
])
def test_wrong_key_stops_at_once_in_plain_words(connect, status, text):
    client, seen = connect(httpx.Response(status, text=text))
    with pytest.raises(KeyRefused, match="refused the key") as e:
        client.ask("s", "u", b"")
    assert len(seen) == 1 and KEY not in str(e.value)


# Limits


@pytest.mark.parametrize("model, gap", [(LITE, 4), (FLASH, 12)])
def test_requests_are_spaced_for_each_model(connect, clock, model, gap):
    client, _ = connect(GOOD, model=model)
    for _ in range(3):
        client.ask("s", "u", b"")
    assert clock.waits == [gap, gap]


def test_spacing_is_shared_between_clients_but_not_between_models(connect, clock):
    connect(GOOD)[0].ask("s", "u", b"")
    connect(GOOD, model=FLASH)[0].ask("s", "u", b"")
    assert clock.waits == []
    connect(GOOD)[0].ask("s", "u", b"")
    assert clock.waits == [4]


@pytest.mark.parametrize("busy, waited", [
    (limit(header="17"), 17), (limit(delay="21.5s"), 21.5), (limit(header="3", delay="30s"), 30), (limit(), 5),
])
def test_minute_limit_is_waited_out(connect, clock, busy, waited):
    client, seen = connect(busy, GOOD)
    assert client.ask("s", "u", b"") and len(seen) == 2
    assert sum(clock.waits) >= waited and sum(clock.waits) <= waited + 5


def test_minute_limit_that_never_ends_stops_the_run(connect, clock):
    client, seen = connect(limit())
    with pytest.raises(QuotaReached, match="per-minute"):
        client.ask("s", "u", b"")
    assert len(seen) == 5 and clock.waits == sorted(clock.waits)  # each wait is longer than the last


@pytest.mark.parametrize("busy", [limit(day=True), limit(day=True, delay="20s"), limit(header="40000")])
def test_daily_limit_stops_at_once(connect, clock, busy):
    client, seen = connect(busy)
    with pytest.raises(QuotaReached, match="daily"):
        client.ask("s", "u", b"")
    assert len(seen) == 1 and clock.waits == []


def test_server_trouble_is_retried_with_pauses_then_reported(connect, clock):
    client, seen = connect(httpx.Response(503, text="overloaded"))
    with pytest.raises(ModelError) as e:
        client.ask("s", "u", b"")
    assert len(seen) == 3 and clock.waits and not isinstance(e.value, (QuotaReached, KeyRefused))


def test_a_closed_client_sends_nothing_more(connect):
    client, seen = connect(limit(), GOOD)
    client.close()
    with pytest.raises(ModelError):
        client.ask("s", "u", b"")
    assert seen == []


def test_requests_are_counted_by_googles_day_and_kept(tmp_path, connect, usage, clock):
    client, _ = connect(limit(), GOOD)
    client.ask("s", "u", b"")
    assert usage.used(LITE) == 2 and usage.used(FLASH) == 0  # a refused request counts too
    assert Usage(tmp_path / "usage.json", clock).used(LITE) == 2
    clock.now = datetime(2026, 12, 26, 7, 59, tzinfo=timezone.utc).timestamp()  # 23.59 in California
    assert usage.used(LITE) == 2
    clock.now += 120
    assert usage.used(LITE) == 0


def test_a_broken_count_starts_again(tmp_path, clock):
    (tmp_path / "usage.json").write_text("{broken")
    usage = Usage(tmp_path / "usage.json", clock)
    assert usage.used(LITE) == 0


# Coordinates


def test_each_model_has_its_own_convention(connect):
    assert connect(GOOD)[0].convention is YX
    assert ModelClient(Settings("ollama", "qwen3-vl:8b-instruct", BASE_URLS["ollama"])).convention is XY
    assert all(p.convention is YX for p in GEMINI.values())


def test_the_same_place_is_written_differently_and_read_the_same():
    left_low = '{"thought":"a","action":"click","x":100,"y":900,"text":""}'
    assert json.loads(XY.to_xy(left_low))["x"] == 100
    read = json.loads(YX.to_xy('{"thought":"a","action":"click","point":[900,100],"text":""}'))
    assert (read["x"], read["y"]) == (100, 900) and "point" not in read


@pytest.mark.parametrize("reply", [
    "broken", "[]", '{"action":"click"}', '{"action":"click","point":[1]}', '{"action":"click","point":"5,5"}',
    '{"action":"click","point":[1,2,3]}', '{"action":"click","x":5,"y":6}',
])
def test_a_point_that_cannot_be_read_is_never_guessed(reply):
    from stuckpoint.actions import InvalidReply, parse_reply
    with pytest.raises(InvalidReply):
        parse_reply(YX.to_xy(reply))


def test_prompt_and_schema_agree_with_the_convention():
    local, _ = build_prompt(NERMIN, "task", [])
    google, _ = build_prompt(NERMIN, "task", [], YX)
    assert "x runs from 0 (left edge)" in local and "[y, x]" not in local
    assert "[y, x]" in google and "point x, y" not in google
    assert {"x", "y"} <= set(XY.schema["properties"]) and "point" not in XY.schema["properties"]
    assert "point" in YX.schema["properties"] and "x" not in YX.schema["properties"]


# Connection check


@pytest.mark.parametrize("point, words", [
    ([200, 800], "connection works"), ([800, 200], "swapped"), ([500, 500], "wrong place"),
])
def test_connection_check_is_one_request_that_also_checks_the_order(connect, point, words):
    answer = {"choices": [{"message": {"content": json.dumps(
        {"thought": "a", "action": "click", "point": point, "text": ""})}}]}
    client, seen = connect(answer)
    ok, message = client.check()
    assert len(seen) == 1 and words in message and ok is (point == [200, 800])
    assert len(seen[0].content) < 20_000


def test_connection_check_does_not_repeat_itself(connect):
    client, seen = connect(limit(), GOOD)
    with pytest.raises(QuotaReached):
        client.check()
    assert len(seen) == 1
