"""The local server behind the screen."""
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from stuckpoint.config import (
    BASE_URLS, GEMINI, GEMINI_KEY_FILE, SETTINGS_FILE, ConfigError, Settings, load_settings, read_gemini_key,
)
from stuckpoint.export import report_file
from stuckpoint.model import ModelClient, ModelError, list_models
from stuckpoint.personas import Persona
from stuckpoint.runs import Busy, RunInput, RunManager, StartError, clean_input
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


def create_app(
    runs_folder: Path, settings_file: Path = SETTINGS_FILE,
    make_client=None, find_models=list_models, personas_file: Path = PERSONAS_FILE,
    key_file: Path = GEMINI_KEY_FILE, usage: Usage | None = None,
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    usage = usage or Usage()
    make_client = make_client or partial(ModelClient, usage=usage)
    store = PersonaStore(personas_file)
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
    def start_error(_, e):
        return JSONResponse({"error": str(e)}, 400)

    @app.exception_handler(ConfigError)
    def config_error(_, e):
        about_key = "Gemini key" in str(e) or key_file.name in str(e)
        text = str(e) if about_key else f"The settings file could not be read ({settings_file.name}): {e}"
        return JSONResponse({"error": text}, 400)

    @app.exception_handler(ModelError)
    def model_error(_, e):
        return JSONResponse({"error": str(e)}, 400)

    @app.exception_handler(RequestValidationError)
    def invalid(_, e):
        return JSONResponse({"error": "Something in the request is missing or wrong."}, 400)

    @app.exception_handler(Busy)
    def busy(_, e):
        return JSONResponse({"error": "Another run is in progress. Wait for it to end, or stop it."}, 409)

    def ollama_url(own: Settings) -> str:
        return own.base_url if own.provider == "ollama" else BASE_URLS["ollama"]

    def pick(given: RunInput | ModelChoice) -> Settings:
        own = load_settings(settings_file, key_file)
        if (given.provider, given.model) == (own.provider, own.model):
            chosen = own
        elif given.provider == "ollama":
            chosen = Settings("ollama", given.model, ollama_url(own))
        elif given.provider == "gemini" and given.model in GEMINI:
            chosen = Settings("gemini", given.model, BASE_URLS["gemini"], read_gemini_key(key_file))
        else:
            raise StartError(f"This model is not in the settings file ({settings_file.name}).")
        if chosen.provider == "ollama":
            found = find_models(chosen.base_url)
            if found is None:
                raise StartError("Ollama is not running. Open the Ollama app and try again.")
            if chosen.model not in found:
                raise StartError(f"The model is not on your computer. Run this in the terminal: ollama pull {chosen.model}")
        return chosen

    def begin(given: RunInput):
        given = clean_input(given)
        return JSONResponse({"id": runs.start(given, pick(given))}, 201)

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
        try:
            has_key = bool(read_gemini_key(key_file))
        except ConfigError:
            has_key = False
        return {
            "ollama_running": found is not None,
            "models": [
                {
                    "provider": s.provider, "model": s.model, "tested": s.tested,
                    "leaves_computer": s.leaves_computer, "selected": s is own,
                    "label": s.model,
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
        if settings.local_server:
            raise StartError("A local model needs no connection test.")
        client = make_client(settings)
        try:
            ok, message = client.check()
        finally:
            client.close()
        return {"ok": ok, "message": message}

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
            **{k: run[k] for k in ("url", "task", "sign", "provider", "model", "size") if k in run},
            personas=tuple(run["chosen"]),
        ))

    @app.post("/api/runs/{run_id}/stop")
    def stop(run_id: str):
        if runs.stop(run_id):
            return {}
        return JSONResponse({"error": "This run has already ended."}, 409)

    @app.get("/runs/{run_id}/{persona}/{name}")
    def picture(run_id: str, persona: str, name: str):
        path = runs.picture(run_id, persona, name)
        return FileResponse(path, media_type="image/png") if path else JSONResponse({}, 404)

    app.mount("/", StaticFiles(directory=SCREEN, html=True))
    return app


def _shown(persona: Persona) -> dict:
    return {
        "id": persona.id, **{f: getattr(persona, f) for f in FIELDS},
        "builtin": persona.builtin, "tested": persona.tested, "limits": persona.limits(),
    }
