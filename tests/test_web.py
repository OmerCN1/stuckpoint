"""The local server and its screen, with a stand-in for the model."""
import json
import re
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from stuckpoint.comment import COMMENT_SCHEMA
from stuckpoint.config import DEFAULT_MODEL
from stuckpoint.model import ModelClient
from stuckpoint.session import SignAlreadyPresent, run_persona
from stuckpoint.usage import Usage
from stuckpoint.web import create_app

RECORDINGS = Path(__file__).parent / "recordings"
MODELS = ["qwen3-vl:8b", "qwen3-vl:8b-instruct", "other-vision:7b"]
COMMENT = {"struggled": True, "why": "The button did not respond. <img src=x onerror=window.hacked=1>", "fix": "Show what is missing."}


class FakeModel:
    """Every persona replays the same recorded run. `hold` keeps the model thinking."""

    def __init__(self):
        self.name, self.hold, self.models = "false_done", threading.Event(), MODELS
        self.hold.set()
        self.used = []
        self.turns = None  # the recording for each turn of a persona, if they differ
        self.delay = 0  # seconds of thinking

    def list_models(self, base_url):
        return self.models

    def make_client(self, settings):
        self.used.append(settings.model)
        return self

    def ask(self, system, user, picture, schema=None):
        self.hold.wait(20)
        time.sleep(self.delay)
        if schema is COMMENT_SCHEMA:
            return json.dumps(COMMENT)
        if self.turns and "What you did" not in user:
            self.name = self.turns.pop(0)
        replies = json.loads((RECORDINGS / f"{self.name}.json").read_text())["replies"]
        done = user.count("\n") - 2 if "What you did" in user else 0
        if self.turns is not None:  # only the last steps are in the message, but they are numbered
            done = max(map(int, re.findall(r"^(\d+)\. ", user, re.MULTILINE)), default=0)
        return replies[min(done, len(replies) - 1)]

    def close(self):
        pass


@pytest.fixture(autouse=True)
def quick_pages(monkeypatch):
    monkeypatch.setattr("stuckpoint.browser.RESPONSE_WAIT", 0.4)


@pytest.fixture
def model():
    return FakeModel()


@pytest.fixture
def app(model, tmp_path):
    return create_app(tmp_path / "runs", tmp_path / "none.toml", model.make_client, model.list_models,
                      tmp_path / "personas.local.json", tmp_path / "gemini-key.txt",
                      Usage(tmp_path / "usage.json"))


@pytest.fixture
def api(app):
    return TestClient(app, base_url="http://127.0.0.1")


def order(site, **changes):
    return {
        "url": site.url + "/checkout.html", "task": "Sipariş ver", "sign": "Siparişiniz alındı",
        "provider": "ollama", "model": "qwen3-vl:8b", **changes,
    }


def finished(api, run_id):
    end = time.monotonic() + 40
    while time.monotonic() < end:
        run = api.get(f"/api/runs/{run_id}").json()
        if run["status"] != "running":
            return run
        time.sleep(0.1)
    pytest.fail("the run did not end")


def test_setup_lists_models_and_what_is_known_about_them(api):
    setup = api.get("/api/setup").json()
    assert setup["ollama_running"] is True
    by_name = {m["model"]: m for m in setup["models"]}
    assert by_name[DEFAULT_MODEL]["selected"] and by_name[DEFAULT_MODEL]["tested"]
    assert by_name["qwen3-vl:8b"]["tested"]
    assert by_name["other-vision:7b"]["tested"] is False
    assert not any(m["leaves_computer"] for m in setup["models"] if m["provider"] == "ollama")


def test_setup_with_an_external_model_never_reveals_the_key(model, tmp_path):
    path = tmp_path / "local.toml"
    path.write_text('provider="gemini"\nmodel="some-model"\napi_key="fake-key-for-tests"')
    api = TestClient(create_app(tmp_path / "runs", path, model.make_client, model.list_models),
                     base_url="http://127.0.0.1")
    r = api.get("/api/setup")
    m = next(m for m in r.json()["models"] if m["model"] == "some-model")
    assert m["selected"] and m["leaves_computer"] and not m["tested"]
    assert "fake-key" not in r.text


@pytest.fixture
def google(tmp_path, model):
    """The server with a key and a made-up Google behind it. Its answers can be changed."""
    usage = Usage(tmp_path / "usage.json")
    state = SimpleNamespace(answer=None, seen=[], key=tmp_path / "gemini-key.txt")
    state.key.write_text("GEMINI_API_KEY=test-only-key-0123456789")

    def handle(request):
        state.seen.append(request)
        return state.answer

    def make(settings):
        return ModelClient(settings, httpx.MockTransport(handle), usage, lambda seconds: None)

    state.api = TestClient(create_app(tmp_path / "runs", tmp_path / "none.toml", make, model.list_models,
                                      tmp_path / "p.json", state.key, usage), base_url="http://127.0.0.1")
    return state


LITE = {"provider": "gemini", "model": "gemini-3.5-flash-lite"}


def test_gemini_is_offered_and_the_local_model_stays_the_default(google):
    r = google.api.get("/api/setup")
    by_name = {m["model"]: m for m in r.json()["models"]}
    lite, flash = by_name["gemini-3.5-flash-lite"], by_name["gemini-3.8-flash"]
    assert by_name[DEFAULT_MODEL]["selected"] and not lite["selected"]
    assert lite["label"] == "Gemini 3.5 Flash-Lite" and flash["label"] == "Gemini 3.8 Flash"
    assert lite["tested"] and not flash["tested"] and lite["leaves_computer"] and lite["key"]
    assert (lite["per_day"], lite["left"], flash["left"]) == (500, 500, 20)
    assert "test-only-key" not in r.text and google.seen == []


def test_missing_key_is_explained_before_a_run(google, site):
    google.key.unlink()
    lite = next(m for m in google.api.get("/api/setup").json()["models"] if m["provider"] == "gemini")
    assert lite["key"] is False
    for path, body in (("/api/runs", order(site, **LITE)), ("/api/connection", LITE)):
        r = google.api.post(path, json=body)
        assert r.status_code == 400 and "gemini-key.txt" in r.json()["error"]


def test_connection_button_makes_one_request_and_counts_it(google):
    google.answer = httpx.Response(200, json={"choices": [{"message": {"content":
        '{"thought":"a","action":"click","point":[200,800],"text":""}'}}]})
    r = google.api.post("/api/connection", json=LITE).json()
    assert r["ok"] is True and "connection works" in r["message"] and len(google.seen) == 1
    lite = next(m for m in google.api.get("/api/setup").json()["models"] if m["model"] == LITE["model"])
    assert lite["left"] == 499
    assert google.api.post("/api/connection", json={"provider": "ollama", "model": "qwen3-vl:8b"}).status_code == 400


def test_wrong_key_is_explained_and_never_shown_or_stored(google, site, tmp_path):
    google.answer = httpx.Response(400, text="API key not valid: test-only-key-0123456789")
    r = google.api.post("/api/connection", json=LITE)
    assert r.status_code == 400 and "refused the key" in r.json()["error"]
    run = finished(google.api, google.api.post("/api/runs", json=order(site, **LITE)).json()["id"])
    assert run["status"] == "failed" and "refused the key" in run["error"]
    kept = [p for p in tmp_path.rglob("*") if p.is_file() and p != google.key]
    assert kept and not any(b"test-only-key" in p.read_bytes() for p in kept)


def test_reaching_the_daily_limit_ends_the_run_as_unfinished(google, site):
    google.answer = httpx.Response(429, json={"error": {"message": "Quota exceeded: requests per day"}})
    run = finished(google.api, google.api.post("/api/runs", json=order(site, **LITE)).json()["id"])
    assert run["status"] == "failed" and run["error"].startswith("Unfinished: the model’s limit is used up")
    (nermin,) = run["personas"]  # the next persona is not started
    assert nermin["outcome"] == "model_stop" and nermin["findings"] == [] and len(google.seen) == 1


NEW = {"provider": "openai", "model": "gpt-6-luna", "key": "test-only-key-0123456789"}


def test_an_added_model_is_used_and_its_key_stays_out_of_sight(google, site, tmp_path):
    """From the key to the end of a run, with a made-up OpenAI that counts in pixels."""
    assert google.api.post("/api/models", json=NEW).status_code == 201
    r = google.api.get("/api/setup")
    luna = next(m for m in r.json()["models"] if m["model"] == "gpt-6-luna")
    assert luna["selected"] and luna["saved"] and luna["leaves_computer"] and not luna["tested"]
    assert next(p for p in r.json()["providers"] if p["id"] == "openai")["has_key"] is True
    google.answer = httpx.Response(200, json={"choices": [{"message": {"content":
        '{"thought":"a","action":"click","x":640,"y":400,"text":""}'}}]})
    given = order(site, provider="openai", model="gpt-6-luna", personas=["mert"])
    run = finished(google.api, google.api.post("/api/runs", json=given).json()["id"])
    step = run["personas"][0]["steps"][0]
    assert (step["x"], step["y"]) == (500, 500)
    assert "1280 pixels wide and 800 pixels high" in json.loads(google.seen[0].content)["messages"][0]["content"]
    page = google.api.get(f"/api/runs/{run['id']}/file").text
    assert not any("test-only-key" in text for text in (r.text, json.dumps(run), page))
    holders = {p.name for p in tmp_path.rglob("*") if p.is_file() and b"test-only-key" in p.read_bytes()}
    assert holders == {"models.local.json", "gemini-key.txt"}


def test_a_removed_model_cannot_be_used(google, site):
    google.api.post("/api/models", json=NEW)
    google.api.post("/api/models/remove", json=NEW)
    setup = google.api.get("/api/setup").json()
    assert "gpt-6-luna" not in [m["model"] for m in setup["models"]]
    r = google.api.post("/api/runs", json=order(site, provider="openai", model="gpt-6-luna"))
    assert r.status_code == 400 and "not set up" in r.json()["error"]


def test_a_model_that_cannot_be_added_is_explained(google):
    r = google.api.post("/api/models", json={**NEW, "key": "short"})
    assert r.status_code == 400 and "pasted" in r.json()["error"] and "short" not in r.text
    r = google.api.post("/api/models", json={**NEW, "key": ["test-only-key-0123456789"]})
    assert r.status_code == 400 and "test-only-key" not in r.text
    r = google.api.post("/api/models", json=NEW, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_the_settings_file_still_decides_the_first_choice(model, tmp_path):
    path = tmp_path / "local.toml"
    path.write_text('model="qwen3-vl:8b"')
    api = TestClient(create_app(tmp_path / "runs", path, model.make_client, model.list_models,
                                key_file=tmp_path / "k"), base_url="http://127.0.0.1")
    api.post("/api/models", json=NEW)
    assert [m["model"] for m in api.get("/api/setup").json()["models"] if m["selected"]] == ["qwen3-vl:8b"]


def test_a_broken_settings_file_is_explained(model, tmp_path):
    path = tmp_path / "local.toml"
    path.write_text("not toml")
    api = TestClient(create_app(tmp_path / "runs", path, model.make_client, model.list_models),
                     base_url="http://127.0.0.1")
    r = api.get("/api/setup")
    assert r.status_code == 400 and "settings file" in r.json()["error"].lower()


def test_a_run_goes_through_both_personas(api, site):
    r = api.post("/api/runs", json=order(site))
    assert r.status_code == 201
    run = finished(api, r.json()["id"])
    assert run["status"] == "done"
    assert [p["persona"] for p in run["personas"]] == ["Nermin", "Mert"]
    nermin = run["personas"][0]
    assert nermin["outcome"] == "claimed_done"
    assert [f["label"] for f in nermin["findings"]] == ["Measured", "Model’s comment"]
    shot = api.get(f"/runs/{run['id']}/nermin/{nermin['steps'][0]['screenshot']}")
    assert shot.status_code == 200 and shot.headers["content-type"] == "image/png"
    listed = api.get("/api/runs").json()
    assert [x["id"] for x in listed] == [run["id"]] and listed[0]["task"] == "Sipariş ver"


def test_repeat_uses_the_same_input(api, site, model):
    first = api.post("/api/runs", json=order(site, model="qwen3-vl:8b-instruct")).json()["id"]
    finished(api, first)
    r = api.post(f"/api/runs/{first}/repeat")
    second = finished(api, r.json()["id"])
    assert second["id"] != first and second["url"] == site.url + "/checkout.html"
    assert set(model.used) == {"qwen3-vl:8b-instruct"}
    assert len(api.get("/api/runs").json()) == 2


def test_stop_ends_the_run_and_frees_the_tool(api, site, model):
    model.hold.clear()
    run_id = api.post("/api/runs", json=order(site)).json()["id"]
    assert api.post("/api/runs", json=order(site)).status_code == 409
    start = time.monotonic()
    assert api.post(f"/api/runs/{run_id}/stop").status_code == 200
    run = finished(api, run_id)
    assert run["status"] == "stopped" and time.monotonic() - start < 6
    assert [p["outcome"] for p in run["personas"]] == ["stopped"]
    model.hold.set()
    assert api.post("/api/runs", json=order(site)).status_code == 201


def test_several_tries_are_counted_together(api, site, model, tmp_path):
    model.turns = ["false_done", "false_done", "completed", "step_limit", "false_done", "false_done"]
    r = api.post("/api/runs", json=order(site, tries=3))
    run = finished(api, r.json()["id"])
    assert run["status"] == "done" and run["tries"] == 3
    # Everyone has a turn before the second round.
    assert [p["folder"] for p in run["personas"]] == ["nermin", "mert", "nermin.2", "mert.2", "nermin.3", "mert.3"]
    assert [p["try"] for p in run["personas"]] == [1, 1, 2, 2, 3, 3]
    nermin, mert = run["repeated"]["people"]
    assert (nermin["finished"], nermin["completed"]) == (3, 1) and mert["completed"] == 0
    assert api.get(f"/runs/{run['id']}/nermin.3/step-01.png").status_code == 200
    for wrong in ("nermin.1", "nermin.9", "nermin.33", "nermin..", "nermin.3.3"):
        assert api.get(f"/runs/{run['id']}/{wrong}/step-01.png").status_code == 404
    assert len(api.get("/api/runs").json()[0]["outcomes"]) == 6
    page = api.get(f"/api/runs/{run['id']}/file").text
    data = json.loads(page.split('id="saved-report">')[1].split("</script>")[0])
    assert len(data["pictures"]) == len(list((tmp_path / "runs" / run["id"]).rglob("*.png")))


def test_one_try_is_the_default_and_repeat_keeps_the_number(api, site):
    once = finished(api, api.post("/api/runs", json=order(site, personas=["mert"])).json()["id"])
    assert once["tries"] == 1 and once["repeated"] is None
    for wrong in (0, 6, "many"):
        assert api.post("/api/runs", json=order(site, tries=wrong)).status_code == 400
    first = finished(api, api.post("/api/runs", json=order(site, personas=["mert"], tries=2)).json()["id"])
    assert finished(api, api.post(f"/api/runs/{first['id']}/repeat").json()["id"])["tries"] == 2


def test_stopping_keeps_the_tries_that_were_finished(api, site, model):
    model.delay = 0.3
    run_id = api.post("/api/runs", json=order(site, personas=["mert"], tries=3)).json()["id"]
    end = time.monotonic() + 30
    while time.monotonic() < end and len(api.get(f"/api/runs/{run_id}").json()["personas"]) < 2:
        time.sleep(0.02)
    model.hold.clear()
    api.post(f"/api/runs/{run_id}/stop")
    run = finished(api, run_id)
    model.hold.set()
    assert run["status"] == "stopped" and [p["outcome"] for p in run["personas"]] == ["claimed_done", "stopped"]
    assert run["repeated"]["people"][0]["finished"] == 1


def test_a_site_that_keeps_the_result_of_an_earlier_try_is_explained(api, site, model, monkeypatch):
    calls = []

    def second_time_is_done(*args):
        calls.append(1)
        if len(calls) == 2:
            raise SignAlreadyPresent("sign")
        return run_persona(*args)

    monkeypatch.setattr("stuckpoint.runs.run_persona", second_time_is_done)
    run = finished(api, api.post("/api/runs", json=order(site, personas=["mert"], tries=2)).json()["id"])
    assert run["status"] == "failed" and "Mert’s try 2" in run["error"] and "already on the page" in run["error"]
    assert len(run["personas"]) == 1


@pytest.mark.parametrize(
    "changes, words",
    [
        ({"url": ""}, "address"),
        ({"url": "ftp://a.test"}, "address"),
        ({"task": " "}, "task is empty"),
        ({"sign": ""}, "success sign"),
        ({"url": "http://127.0.0.1:9"}, "did not open"),
        ({"model": "missing:1b"}, "ollama pull missing:1b"),
        ({"provider": "openai"}, "settings"),
        ({"sign": "Teslimat bilgileri"}, "already"),
    ],
)
def test_problems_are_explained_before_the_run_starts(api, site, changes, words):
    r = api.post("/api/runs", json=order(site, **changes))
    assert r.status_code == 400 and words in r.json()["error"].lower()
    assert api.get("/api/runs").json() == []


def test_a_page_that_answers_with_an_error_is_explained(api, site):
    r = api.post("/api/runs", json=order(site, url=site.url + "/missing.html"))
    assert r.status_code == 400 and "404" in r.json()["error"]


def test_ollama_not_running_is_explained(api, site, model):
    model.models = None
    assert api.get("/api/setup").json()["ollama_running"] is False
    r = api.post("/api/runs", json=order(site))
    assert r.status_code == 400 and "ollama is not running" in r.json()["error"].lower()


def test_address_may_be_typed_without_http(api, site):
    r = api.post("/api/runs", json=order(site, url=order(site)["url"].removeprefix("http://")))
    assert r.status_code == 201
    finished(api, r.json()["id"])


def test_run_cut_off_by_a_restart_is_not_shown_as_running(api, tmp_path):
    folder = tmp_path / "runs" / "20260101-000000-abcd"
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps({"id": folder.name, "status": "running", "url": "http://a.test",
        "task": "t", "sign": "s", "provider": "ollama", "model": "m", "created": "2026-01-01T00:00:00", "error": ""}))
    assert api.get(f"/api/runs/{folder.name}").json()["status"] == "failed"
    assert api.get("/api/runs").json()[0]["status"] == "failed"


def test_screen_size_is_chosen_and_kept_for_a_repeat(api, site):
    assert api.post("/api/runs", json=order(site, size="watch")).status_code == 400
    first = finished(api, api.post("/api/runs", json=order(site, size="phone")).json()["id"])
    assert first["personas"][0]["viewport"] == [390, 844]
    second = finished(api, api.post(f"/api/runs/{first['id']}/repeat").json()["id"])
    assert second["size"] == "phone"


def test_runs_from_before_sizes_can_be_repeated(api, site, tmp_path):
    first = finished(api, api.post("/api/runs", json=order(site)).json()["id"])
    path = tmp_path / "runs" / first["id"] / "run.json"
    path.write_text(json.dumps({k: v for k, v in json.loads(path.read_text()).items() if k != "size"}))
    again = finished(api, api.post(f"/api/runs/{first['id']}/repeat").json()["id"])
    assert again["size"] == "laptop" and again["personas"][0]["viewport"] == [1280, 800]


AYSE = {"name": "Ayşe", "age": 45, "description": "Accountant <img src=x onerror=window.hacked=1>",
        "experience": "low", "blur": 1, "step_limit": 4, "size": "tablet"}


def test_personas_can_be_made_changed_and_deleted(api):
    ready = api.get("/api/personas").json()
    assert [p["id"] for p in ready[:2]] == ["nermin", "mert"] and "identity" not in ready[0]
    made = api.post("/api/personas", json=AYSE).json()
    assert made["builtin"] is False and made["limits"]
    assert api.put(f"/api/personas/{made['id']}", json={**AYSE, "age": 46}).json()["age"] == 46
    assert api.put("/api/personas/nermin", json=AYSE).status_code == 400
    bad = api.post("/api/personas", json={**AYSE, "name": "Can", "blur": 99})
    assert bad.status_code == 400 and "blur" in bad.json()["error"].lower()
    assert api.delete(f"/api/personas/{made['id']}").status_code == 200
    assert api.delete("/api/personas/mert").status_code == 400
    assert api.post("/api/personas", json=AYSE, headers={"Origin": "http://evil.test"}).status_code == 403


def test_a_run_uses_the_chosen_personas_with_their_own_limits(api, site, model):
    made = api.post("/api/personas", json=AYSE).json()
    model.name = "step_limit"
    first = finished(api, api.post("/api/runs", json=order(site, personas=[made["id"]])).json()["id"])
    (ayse,) = first["personas"]
    assert ayse["persona"] == "Ayşe" and len(ayse["steps"]) == 4 and ayse["viewport"] == [820, 1180]
    assert ayse["steps"][0]["result"]["typed"] == "Ayşe Example"
    assert api.get(f"/runs/{first['id']}/{made['id']}/step-01.png").status_code == 200
    api.delete(f"/api/personas/{made['id']}")
    assert api.get(f"/api/runs/{first['id']}").json()["personas"][0]["persona"] == "Ayşe"  # the past stays
    again = api.post(f"/api/runs/{first['id']}/repeat")
    assert again.status_code == 400 and "deleted" in again.json()["error"]


@pytest.mark.parametrize("chosen", [[], ["nobody"], ["mert", "mert"], ["../x"]])
def test_a_run_needs_known_personas(api, site, chosen):
    assert api.post("/api/runs", json=order(site, personas=chosen)).status_code == 400


def test_runs_from_before_the_choice_have_both(api, site, tmp_path):
    first = finished(api, api.post("/api/runs", json=order(site)).json()["id"])
    path = tmp_path / "runs" / first["id"] / "run.json"
    old = {k: v for k, v in json.loads(path.read_text()).items() if k not in ("personas", "names")}
    path.write_text(json.dumps(old))
    assert [p["persona"] for p in api.get(f"/api/runs/{first['id']}").json()["personas"]] == ["Nermin", "Mert"]


@pytest.mark.parametrize("path", ["/api/runs/..", "/api/runs/nope", "/runs/..%2f..%2fx/nermin/step-01.png",
                                  "/runs/20260101-000000-abcd/nermin/log.json"])
def test_only_run_pictures_are_served(api, path):
    assert api.get(path).status_code == 404


def test_other_sites_cannot_use_the_server(api, site):
    assert api.post("/api/runs", json=order(site), headers={"Origin": "http://evil.test"}).status_code == 403
    assert api.get("/api/setup", headers={"Host": "evil.test"}).status_code == 400
    assert "default-src 'self'" in api.get("/").headers["content-security-policy"]


# The screen itself, in a real browser.


@pytest.fixture
def screen(app, chromium):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    page = chromium.new_page(viewport={"width": 1440, "height": 900})
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.goto(f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/")
    yield page
    page.close()
    server.should_exit = True
    thread.join(5)
    assert [p for p in problems if "400" not in p] == []


def fill(page, site, **changes):
    values = order(site, **changes)
    page.get_by_label("Site address").fill(values["url"])
    page.get_by_label("Task").fill(values["task"])
    page.get_by_label("Success sign").fill(values["sign"])
    page.get_by_role("button", name="Start the run").click()


def test_screen_from_form_to_report(screen, site, model):
    model.hold.clear()
    fill(screen, site, task="Sipariş ver <img src=x onerror=window.hacked=1>")
    screen.get_by_role("button", name="Stop").wait_for()
    screen.get_by_text("Step 1 of 20").wait_for()
    screen.get_by_role("img", name="The screen Nermin is looking at").wait_for()
    model.hold.set()
    screen.get_by_role("heading", name="Findings").wait_for(timeout=40000)
    body = screen.locator("body")
    assert "do not replace real people" in body.inner_text()
    assert "null" not in body.inner_text() and "undefined" not in body.inner_text()
    assert "Measured" in body.inner_text() and "Model’s comment" in body.inner_text()
    assert "<img src=x onerror" in body.inner_text()  # shown as text
    assert screen.evaluate("window.hacked") is None
    model.name = "step_limit"
    player = screen.get_by_role("region", name="Mert")
    player.get_by_role("button", name="Next step").click()
    assert "Step 2 of 4" in player.inner_text()
    assert screen.evaluate("document.documentElement.scrollWidth <= innerWidth")
    screen.get_by_role("button", name="Run again").click()
    screen.get_by_role("heading", name="Findings").wait_for(state="detached")
    screen.get_by_role("heading", name="Findings").wait_for(timeout=40000)
    mert = screen.get_by_role("article").filter(has_text="Mert")
    assert mert.count() == 1 and "Model’s comment" in mert.inner_text() and "Measured" in mert.inner_text()
    screen.get_by_role("link", name="New run").click()
    runs = screen.get_by_role("listitem").filter(has_text="Sipariş ver")
    runs.first.wait_for()
    assert runs.count() == 2


def test_the_cost_of_more_tries_is_shown_before_the_start(screen):
    screen.get_by_label("Model").select_option(label="Gemini 3.5 Flash-Lite")
    once = screen.locator(".estimate").inner_text()
    screen.get_by_label("How often should each one try?").select_option("5")
    assert screen.locator(".estimate").inner_text() != once
    assert "160 requests at most, for 5 tries each" in screen.locator("main").inner_text()
    for name in ("Elif", "Deniz"):
        screen.get_by_role("checkbox", name=name).check()
    said = screen.locator("main").inner_text()
    assert "370 requests" in said and "may not finish today" not in said
    screen.get_by_label("Model").select_option(label="Gemini 3.8 Flash, not tested")
    assert "may not finish today" in screen.locator("main").inner_text()


def test_the_report_counts_how_often_a_problem_came_up(screen, site, model, tmp_path):
    model.turns = ["false_done", "false_done", "completed", "false_done", "false_done", "step_limit"]
    screen.get_by_label("How often should each one try?").select_option("3")
    fill(screen, site)
    screen.get_by_text("Try 1 of 3. Step").wait_for()
    screen.get_by_role("heading", name="Findings").wait_for(timeout=90000)
    body = screen.locator("body").inner_text()
    assert "null" not in body and "undefined" not in body and "NaN" not in body
    nermin = screen.get_by_role("region", name="Nermin")
    assert "Reached the success sign in 1 of 3 tries" in nermin.inner_text()
    nermin.get_by_role("button", name="Try 2").click()
    assert nermin.locator(".shot img").get_attribute("src").split("/")[-2] == "nermin.2"
    often = screen.locator("article .often").all_inner_texts()
    assert any(t.startswith("Seen in 2 of 3 tries") for t in often) and any(t.startswith("Said after try") for t in often)
    second = screen.get_by_role("article").filter(has_text="Seen in").filter(has_text="Mert").first
    second.locator(".shot").click()  # opens the try that the finding came from
    assert screen.get_by_role("button", name="Run again (3 tries each)").is_visible()
    screen.screenshot(path=tmp_path / "tries.png", full_page=True)
    screen.set_viewport_size({"width": 400, "height": 800})
    assert screen.evaluate("document.documentElement.scrollWidth <= innerWidth")
    screen.get_by_role("link", name="New run").click()
    screen.get_by_text("Nermin: Reached the success sign in 1 of 3 tries").wait_for()


def test_a_comment_the_measurement_contradicts_is_shown_apart(screen, site, model, monkeypatch):
    monkeypatch.setitem(COMMENT, "why", "The text is small and pale.")
    fill(screen, site)
    aside = screen.get_by_role("heading", name="Not counted as findings").locator("..")
    aside.wait_for(timeout=40000)
    assert aside.get_by_role("listitem").count() == 2 and "The tool checked" in aside.inner_text()
    findings = screen.get_by_role("article")
    assert findings.count() == 2 and "small and pale" not in " ".join(findings.all_inner_texts())


REPAIR = ("if (filled && document.getElementById('terms').checked)", "if (filled)")


def test_the_report_lists_what_no_persona_tried(screen, site, model):
    fill(screen, site)  # in this recording nobody ticks the box
    listed = screen.get_by_role("region", name="What nobody tried")
    listed.wait_for(timeout=40000)
    said = listed.inner_text()
    assert "used 3 of the 4" in said and "Sözleşmeyi onaylıyorum field" in said and "Adres" not in said
    assert "undefined" not in said and "null" not in said


def test_a_stopped_or_older_run_has_no_list_of_untried_controls(api, site, model, tmp_path):
    run_id = api.post("/api/runs", json=order(site, personas=["mert"])).json()["id"]
    assert finished(api, run_id)["untried"]["total"] == 4
    path = tmp_path / "runs" / run_id / "mert" / "log.json"
    log = json.loads(path.read_text())
    del log["controls"]
    path.write_text(json.dumps(log))
    assert api.get(f"/api/runs/{run_id}").json()["untried"] is None
    model.hold.clear()
    run_id = api.post("/api/runs", json=order(site)).json()["id"]
    assert api.get(f"/api/runs/{run_id}").json()["untried"] is None
    api.post(f"/api/runs/{run_id}/stop")
    assert finished(api, run_id)["untried"] is None
    model.hold.set()


def test_two_runs_of_the_same_input_are_compared(api, site, model):
    model.name = "completed"
    first = api.post("/api/runs", json=order(site, personas=["nermin"])).json()["id"]
    finished(api, first)
    assert api.get(f"/api/runs/{first}/comparison").json() == {"choices": []}
    site.changes["/checkout.html"] = REPAIR
    time.sleep(1.1)  # the order of runs is known to the second
    second = api.post(f"/api/runs/{first}/repeat").json()["id"]
    finished(api, second)
    found = api.get(f"/api/runs/{second}/comparison").json()
    assert found["before"] == first and [c["id"] for c in found["choices"]] == [first]
    assert [(p["status"], p["place"]) for p in found["problems"]] == [("gone", "Siparişi tamamla")]
    assert found == api.get(f"/api/runs/{second}/comparison?before={first}").json()
    assert api.get(f"/api/runs/{first}/comparison?before={second}").json() == {"error": "This run was not found."}
    assert api.get("/api/runs/20260101-000000-abcd/comparison").status_code == 404
    other = finished(api, api.post("/api/runs", json=order(site, task="Başka", personas=["nermin"])).json()["id"])
    assert api.get(f"/api/runs/{other['id']}/comparison").json() == {"choices": []}


def test_the_report_shows_what_changed_since_the_earlier_run(screen, site, model):
    model.name = "completed"
    fill(screen, site)
    screen.get_by_role("heading", name="Findings").wait_for(timeout=40000)
    assert screen.get_by_text("What changed").count() == 0
    site.changes["/checkout.html"] = REPAIR
    screen.get_by_role("button", name="Run again").click()
    changes = screen.get_by_role("region", name="What changed since the earlier run")
    changes.wait_for(timeout=60000)
    said = changes.inner_text()
    assert "1 gone" in said and "Gone (1)" in said and "pressed" in said
    assert "null" not in said and "undefined" not in said
    for name in ("Before: the screen of Nermin", "After: the screen of Nermin"):
        image = changes.get_by_role("img", name=name)
        image.scroll_into_view_if_needed()
        assert image.evaluate("async i => { await i.decode(); return i.naturalWidth; }") == 1280
    assert changes.get_by_label("Compare with").locator("option").count() == 1
    screen.set_viewport_size({"width": 400, "height": 800})
    assert screen.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_the_file_holds_only_what_the_report_shows(api, site, tmp_path):
    run_id = api.post("/api/runs", json=order(site, task="Buy </script><script>window.hacked=1</script>")).json()["id"]
    finished(api, run_id)
    r = api.get(f"/api/runs/{run_id}/file")
    assert r.status_code == 200 and r.headers["content-disposition"] == f'attachment; filename="stuckpoint-{run_id}.html"'
    assert r.text.count("</script>") == 2 and "window.hacked=1</script>" not in r.text
    data = json.loads(r.text.split('id="saved-report">')[1].split("</script>")[0])
    assert data["comparison"] is None and data["run"]["task"].startswith("Buy </script>")
    for person in data["run"]["personas"]:
        assert not {"readable", "final_text", "model_message", "controls"} & set(person)
        assert not {"hard_to_read", "doubtful_text", "controls", "error"} & set(person["steps"][0])
    assert data["run"]["untried"]["controls"]
    originals = list((tmp_path / "runs" / run_id).rglob("*.png"))
    assert len(data["pictures"]) == len(originals)
    assert len(data["images"]) == len({p.read_bytes() for p in originals}) < len(originals)  # each picture once
    assert str(tmp_path) not in r.text


def test_the_file_needs_a_run_that_has_ended(api, site, model):
    assert api.get("/api/runs/20260101-000000-abcd/file").status_code == 404
    model.hold.clear()
    run_id = api.post("/api/runs", json=order(site)).json()["id"]
    assert api.get(f"/api/runs/{run_id}/file").status_code == 409
    api.post(f"/api/runs/{run_id}/stop")
    finished(api, run_id)
    model.hold.set()
    assert api.get(f"/api/runs/{run_id}/file").status_code == 200
    assert api.get(f"/api/runs/{run_id}/file?before=20260101-000000-abcd").status_code == 404


def test_the_downloaded_report_works_on_its_own(screen, site, model, chromium, tmp_path):
    model.name = "completed"
    fill(screen, site, task="Sipariş ver <img src=x onerror=window.hacked=1>")
    screen.get_by_role("heading", name="Findings").wait_for(timeout=40000)
    site.changes["/checkout.html"] = REPAIR
    time.sleep(1.1)  # the order of runs is known to the second
    screen.get_by_role("button", name="Run again").click()
    screen.get_by_role("region", name="What changed since the earlier run").wait_for(timeout=60000)
    with screen.expect_download() as waiting:
        screen.get_by_role("link", name="Download report").click()
    path = tmp_path / waiting.value.suggested_filename
    waiting.value.save_as(path)
    assert path.suffix == ".html"

    context = chromium.new_context(viewport={"width": 1440, "height": 900}, offline=True)
    page, problems, asked = context.new_page(), [], []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.on("request", lambda r: asked.append(r.url) if not r.url.startswith(("file:", "data:")) else None)
    page.goto(path.as_uri())
    changes = page.get_by_role("region", name="What changed since the earlier run")
    changes.wait_for()
    said = page.locator("body").inner_text()
    assert "1 gone" in said and "Compared with" in said and "do not replace real people" in said
    assert "null" not in said and "undefined" not in said and "<img src=x onerror" in said
    assert page.evaluate("window.hacked") is None
    for name in ("Run again", "New run", "Download report", "Open it"):
        assert page.get_by_text(name, exact=True).count() == 0
    player = page.get_by_role("region", name="Nermin")
    player.get_by_role("button", name="Next step").click()
    assert "Step 2 of" in player.inner_text()
    assert page.evaluate("""async () => {
      const all = [...document.images];
      await Promise.all(all.map(i => i.decode()));
      return all.length > 4 && all.every(i => i.naturalWidth > 0);
    }""")
    page.screenshot(path=tmp_path / "saved.png", full_page=True)
    page.set_viewport_size({"width": 400, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    context.close()
    assert problems == [] and asked == []


def test_runs_with_several_tries_are_compared_and_downloaded(api, screen, site, model, tmp_path):
    model.turns = ["completed"] * 4
    first = api.post("/api/runs", json=order(site, personas=["nermin"], tries=2)).json()["id"]
    finished(api, first)
    site.changes["/checkout.html"] = REPAIR
    time.sleep(1.1)  # the order of runs is known to the second
    second = finished(api, api.post(f"/api/runs/{first}/repeat").json()["id"])
    screen.goto(screen.url + "#/run/" + second["id"])
    online = screen.get_by_role("region", name="What changed since the earlier run")
    online.wait_for()
    saved = tmp_path / "saved.html"
    saved.write_text(api.get(f"/api/runs/{second['id']}/file").text, encoding="utf-8")
    offline = screen.context.browser.new_page()
    offline.goto(saved.as_uri())
    for page in (screen, offline):
        changes = page.get_by_role("region", name="What changed since the earlier run")
        said = changes.inner_text()
        assert "1 gone" in said and said.count("Reached the success sign in 2 of 2 tries") == 2
        assert "at least one try" in said and "undefined" not in page.locator("body").inner_text()
        page.get_by_role("region", name="Nermin").get_by_role("button", name="Try 2").click()
        assert page.evaluate("""async () => {
          await Promise.all([...document.images].map(i => i.decode()));
          return document.images.length > 3 && [...document.images].every(i => i.naturalWidth > 0);
        }""")
    offline.close()


def marker_offset(page):
    """Where the marker's centre is on the picture, from 0 to 1000 as the model counts."""
    return page.evaluate("""() => {
      const m = document.querySelector('.press').getBoundingClientRect();
      const p = document.querySelector('.press').parentElement.querySelector('img').getBoundingClientRect();
      return [(m.x + m.width / 2 - p.x) / p.width * 1000, (m.y + m.height / 2 - p.y) / p.height * 1000];
    }""")


@pytest.mark.parametrize("width", [1440, 700])
def test_live_view_shows_where_the_persona_acts_before_the_page_moves_on(screen, site, model, width):
    screen.set_viewport_size({"width": width, "height": 900})
    model.hold.clear()
    fill(screen, site)
    screen.get_by_text("Step 1 of 20").wait_for()
    assert screen.locator(".press").count() == 0
    model.delay = 1.5
    model.hold.set()  # the recorded run types a name, types an address, then clicks
    screen.get_by_text("Typing: Ad soyad (“Nermin Example”)").wait_for()
    assert marker_offset(screen) == pytest.approx([237, 268], abs=2)
    assert screen.locator(".live img").get_attribute("src").endswith("step-01.png")
    screen.get_by_text("Clicking: Siparişi tamamla").wait_for(timeout=20000)
    assert marker_offset(screen) == pytest.approx([161, 476], abs=2)
    assert screen.locator(".live img").get_attribute("src").endswith("step-03.png")


def test_screen_shows_problems_next_to_the_form_and_keeps_what_was_typed(screen, site):
    fill(screen, site, sign="Teslimat bilgileri")
    alert = screen.get_by_role("alert")
    alert.filter(has_text="already").wait_for()
    assert screen.get_by_label("Task").input_value() == "Sipariş ver"


def test_whole_form_fits_a_laptop_screen(screen):
    screen.set_viewport_size({"width": 1280, "height": 800})
    box = screen.get_by_role("button", name="Start the run").bounding_box()
    assert box["y"] + box["height"] <= 790


def test_making_a_persona_on_the_screen(screen, site):
    screen.get_by_role("link", name="Personas").click()
    screen.get_by_role("heading", name="Personas", exact=True).wait_for()
    nermin = screen.get_by_role("listitem").filter(has_text="Nermin")
    assert nermin.get_by_role("button", name="Delete").count() == 0
    assert "not tried yet" in screen.locator("main").inner_text()
    screen.get_by_role("button", name="New persona").click()
    screen.get_by_label("Name", exact=True).fill("Ayşe")
    screen.get_by_label("Age", exact=True).fill("45")
    screen.get_by_label("Short description").fill("Accountant <img src=x onerror=window.hacked=1>")
    assert "has no limit that" in screen.locator("main").inner_text()  # nothing enforced yet
    screen.get_by_label("Blur").fill("2.5")
    assert "has no limit that" not in screen.locator("main").inner_text()
    assert "blur(2.5px)" in screen.locator(".sample").evaluate("e => getComputedStyle(e).filter")
    screen.get_by_role("button", name="Save").click()
    ayse = screen.get_by_role("listitem").filter(has_text="Ayşe")
    ayse.wait_for()
    assert "<img src=x" in ayse.inner_text() and screen.evaluate("window.hacked") is None
    ayse.get_by_role("button", name="Copy").click()
    assert screen.get_by_label("Name", exact=True).input_value() == "Ayşe copy"
    screen.get_by_role("button", name="Cancel").click()
    screen.get_by_role("link", name="New run").click()
    screen.get_by_role("checkbox", name="Ayşe").check()
    before = screen.locator(".estimate").inner_text()
    screen.get_by_role("checkbox", name="Nermin").uncheck()
    assert screen.locator(".estimate").inner_text() != before
    screen.get_by_role("link", name="Personas").click()
    ayse.get_by_role("button", name="Delete").click()
    ayse.get_by_role("button", name="Yes, delete").click()
    ayse.wait_for(state="detached")


def test_choosing_gemini_warns_and_offers_the_connection_check(screen):
    warning = screen.get_by_text("Screenshots go to Google")
    button = screen.get_by_role("button", name="Test the connection")
    assert not warning.is_visible() and not button.is_visible()
    screen.get_by_label("Model").select_option(label="Gemini 3.5 Flash-Lite")
    warning.wait_for()
    said = screen.locator("main").inner_text()
    assert "may use them to improve" in said and "made-up data" in said
    assert "32 requests at most" in said and "500" in said
    button.click()
    screen.get_by_text("gemini-key.txt").first.wait_for()  # there is no key yet
    screen.get_by_label("Model").select_option(label="qwen3-vl:8b-instruct")
    assert not warning.is_visible() and not button.is_visible()


def test_adding_a_model_on_the_screen(screen, model, tmp_path):
    model.models = None  # no Ollama on this computer
    model.check = lambda: (True, "The connection works.")
    screen.reload()
    screen.get_by_text("Ollama is not running").wait_for()
    screen.get_by_label("Task").fill("Typed before")
    screen.get_by_role("button", name="Use another model").click()
    dialog = screen.get_by_role("dialog", name="Use another model")
    dialog.get_by_label("Provider").select_option(label="Claude")
    assert "Get a key from Claude" in dialog.inner_text() and not dialog.get_by_label("Address").is_visible()
    dialog.get_by_label("Model name").fill("claude-haiku-5-5")
    dialog.get_by_role("button", name="Save and test").click()
    dialog.get_by_text("Enter your Claude key").wait_for()
    dialog.get_by_label("API key").fill("test-only-key-0123456789")
    assert dialog.get_by_label("API key").get_attribute("type") == "password"
    dialog.get_by_role("button", name="Save and test").click()
    screen.get_by_text("The connection works.").wait_for()
    said = screen.locator("main").inner_text()
    assert "go to Anthropic" in said and "may cost you money" in said and "Ollama is not running" not in said
    assert screen.get_by_label("Task").input_value() == "Typed before"
    assert "test-only-key" not in screen.content() and model.used == ["claude-haiku-5-5"]
    screen.reload()
    picker = screen.get_by_label("Model", exact=True)
    picker.wait_for()
    assert picker.evaluate("e => e.selectedOptions[0].text") == "claude-haiku-5-5 (Claude), not tested"
    screen.get_by_role("button", name="Use another model").click()
    dialog.get_by_text("A key is saved already").wait_for()
    dialog.get_by_label("Provider").select_option(label="Another address")
    dialog.get_by_label("Address").fill("http://localhost:1234/v1")
    dialog.get_by_label("Model name").fill("local-vision")
    dialog.get_by_label("Model name").press("Enter")
    screen.get_by_text("Free. Screenshots stay on your computer.").wait_for()
    screen.get_by_role("button", name="Remove this model").click()
    screen.get_by_text("Ollama is not running").wait_for()
    assert "test-only-key" in (tmp_path / "models.local.json").read_text()  # Claude is still there


def test_stop_button(screen, site, model):
    model.hold.clear()
    fill(screen, site)
    stop = screen.get_by_role("button", name="Stop").element_handle()
    screen.get_by_text("Step 1 of 20").wait_for()
    assert stop.is_visible()  # not replaced while the view updates, or a click could be lost
    stop.click()
    screen.get_by_text("The run was stopped").first.wait_for(timeout=8000)
    model.hold.set()
