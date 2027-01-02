"""The local server behind the screen."""
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from stuckpoint.config import (
    BASE_URLS, GEMINI, GEMINI_KEY_FILE, SETTINGS_FILE, ConfigError, Settings, load_settings,
)
from stuckpoint.connections import PROVIDERS, ConnectionProblem
from stuckpoint.export import report_file
from stuckpoint.folder import shown
from stuckpoint.model import ModelClient, ModelError, list_models
from stuckpoint.personas import Persona
from stuckpoint.runs import (
    Busy, RunInput, RunManager, StartError, choose_model, clean_input, config_problem,
    connections_of, ollama_url,
)
from stuckpoint.store import FIELDS, PERSONAS_FILE, PersonaError, PersonaStore
from stuckpoint.usage import Usage

SCREEN = Path(__file__).parent / "screen"
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-cache",
}


@dataclass(frozen=True)
class ModelChoice:
    provider: str
    model: str


@dataclass(frozen=True)
class NewModel(ModelChoice):
    address: str = ""
    key: str = field(default="", repr=False)


def create_app(
    runs_folder: Path, settings_file: Path = SETTINGS_FILE,
    make_client=None, find_models=list_models, personas_file: Path = PERSONAS_FILE,
    key_file: Path = GEMINI_KEY_FILE, usage: Usage | None = None,
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    usage = usage or Usage()
    make_client = make_client or partial(ModelClient, usage=usage)
    store = PersonaStore(personas_file)
    connections = connections_of(settings_file, key_file)
    runs = RunManager(runs_folder, make_client, store)

    # Sites open in other tabs must not be able to read runs or start them.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def guard(request: Request, call_next):
        sender = request.headers.get("origin")
        if sender and urlsplit(sender).netloc != request.headers.get("host"):
            return JSONResponse({"error": "This request came from another site."}, 403)
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    @app.exception_handler(StartError)
    @app.exception_handler(PersonaError)
    @app.exception_handler(ConnectionProblem)
    def start_error(_, e):
        return JSONResponse({"error": str(e)}, 400)

    @app.exception_handler(ConfigError)
    def config_error(_, e):
        return JSONResponse({"error": config_problem(e, settings_file, key_file)}, 400)

    @app.exception_handler(ModelError)
    def model_error(_, e):
        return JSONResponse({"error": str(e)}, 400)

    @app.exception_handler(RequestValidationError)
    def invalid(_, e):
        return JSONResponse({"error": "Something in the request is missing or wrong."}, 400)

    @app.exception_handler(Busy)
    def busy(_, e):
        return JSONResponse({"error": "Another run is in progress. Wait for it to end, or stop it."}, 409)

    def pick(given: RunInput | ModelChoice) -> Settings:
        return choose_model(given.provider, given.model, settings_file, key_file, find_models)

    def begin(given: RunInput):
        given = clean_input(given)
        run_id = runs.start(given, pick(given))
        connections.choose(given.provider, given.model)
        return JSONResponse({"id": run_id}, 201)

    @app.get("/api/setup")
    def setup():
        own = load_settings(settings_file, key_file)
        found = find_models(ollama_url(own))
        choices = [own] + [
            Settings("ollama", name, ollama_url(own)) for name in found or []
            if (own.provider, own.model) != ("ollama", name)
        ] + [
            Settings("gemini", name, BASE_URLS["gemini"]) for name in GEMINI
            if (own.provider, own.model) != ("gemini", name)
        ]
        saved = connections.models()
        choices += [s for s in saved if (own.provider, own.model) != (s.provider, s.model)]
        # What was last used on the screen, unless the settings file names a model.
        last = None if settings_file.exists() else connections.chosen
        selected = next((s for s in choices if (s.provider, s.model) == last), own)
        has_key = connections.has_key("gemini")
        return {
            "providers": [
                {"id": name, "name": p.name, "models": p.models, "key_page": p.key_page,
                 "has_key": name != "custom" and connections.has_key(name)}
                for name, p in PROVIDERS.items()
            ],
            "key_file": shown(key_file),
            "ollama_running": found is not None,
            "models": [
                {
                    "provider": s.provider, "model": s.model, "tested": s.tested,
                    "leaves_computer": s.leaves_computer, "selected": s is selected,
                    "label": s.model, "saved": s in saved, "address": s.base_url if s.provider == "custom" else None,
                    "company": PROVIDERS[s.provider].company if s.provider in PROVIDERS else None,
                    "testable": not (s.provider == "ollama" and s.local_server),
                    **({
                        "label": s.preset.label if s.model in GEMINI else s.model,
                        "key": has_key or bool(s.api_key), "per_day": s.preset.per_day,
                        "left": max(0, s.preset.per_day - usage.used(s.model)),
                    } if s.preset else {}),
                }
                for s in choices
            ],
        }

    @app.post("/api/connection")
    def try_connection(given: ModelChoice):
        settings = pick(given)
        if settings.provider == "ollama" and settings.local_server:
            raise StartError("A local model needs no connection test.")
        client = make_client(settings)
        try:
            ok, message = client.check()
        finally:
            client.close()
        return {"ok": ok, "message": message}

    @app.post("/api/models")
    def add_model(given: NewModel):
        added = connections.add(given.provider, given.model, given.address, given.key)
        return JSONResponse({"provider": added.provider, "model": added.model}, 201)

    @app.post("/api/models/remove")
    def remove_model(given: ModelChoice):
        connections.remove(given.provider, given.model)
        return {}

    @app.get("/api/personas")
    def list_personas():
        return [_shown(p) for p in store.all()]

    @app.post("/api/personas")
    def add_persona(data: dict):
        return JSONResponse(_shown(store.save(data)), 201)

    @app.put("/api/personas/{persona_id}")
    def change_persona(persona_id: str, data: dict):
        return _shown(store.save(data, persona_id))

    @app.delete("/api/personas/{persona_id}")
    def delete_persona(persona_id: str):
        store.delete(persona_id)
        return {}

    @app.get("/api/runs")
    def list_runs():
        return runs.list()

    @app.post("/api/runs")
    def start(given: RunInput):
        return begin(given)

    @app.get("/api/runs/{run_id}")
    def get(run_id: str):
        run = runs.get(run_id)
        return run or JSONResponse({"error": "This run was not found."}, 404)

    @app.get("/api/runs/{run_id}/comparison")
    def comparison(run_id: str, before: str | None = None):
        return runs.comparison(run_id, before) or JSONResponse({"error": "This run was not found."}, 404)

    @app.get("/api/runs/{run_id}/file")
    def one_file(run_id: str, before: str | None = None):
        run, compared = runs.get(run_id), runs.comparison(run_id, before)
        if not run or not compared:
            return JSONResponse({"error": "This run was not found."}, 404)
        if run["status"] == "running":
            return JSONResponse({"error": "This run is still in progress. Wait for it to end."}, 409)
        page = report_file(run, compared if compared["choices"] else None, runs.picture)
        return HTMLResponse(page, headers={"Content-Disposition": f'attachment; filename="stuckpoint-{run_id}.html"'})

    @app.post("/api/runs/{run_id}/repeat")
    def repeat(run_id: str):
        run = runs.get(run_id)
        if not run:
            return JSONResponse({"error": "This run was not found."}, 404)
        return begin(RunInput(
            **{k: run[k] for k in ("url", "task", "sign", "provider", "model", "size", "tries") if k in run},
            personas=tuple(run["chosen"]),
        ))

    @app.post("/api/runs/{run_id}/stop")
    def stop(run_id: str):
        if runs.stop(run_id):
            return {}
        return JSONResponse({"error": "This run has already ended."}, 409)

    @app.get("/runs/{run_id}/{folder}/{name}")
    def picture(run_id: str, folder: str, name: str):
        path = runs.picture(run_id, folder, name)
        return FileResponse(path, media_type="image/png") if path else JSONResponse({}, 404)

    app.mount("/", StaticFiles(directory=SCREEN, html=True))
    return app


def _shown(persona: Persona) -> dict:
    return {
        "id": persona.id, **{f: getattr(persona, f) for f in FIELDS},
        "builtin": persona.builtin, "tested": persona.tested, "limits": persona.limits(),
    }
