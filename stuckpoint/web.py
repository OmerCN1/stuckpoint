"""The local server behind the screen."""
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from stuckpoint.config import BASE_URLS, SETTINGS_FILE, ConfigError, Settings, load_settings
from stuckpoint.model import ModelClient, list_models
from stuckpoint.personas import Persona
from stuckpoint.runs import Busy, RunInput, RunManager, StartError, clean_input
from stuckpoint.store import FIELDS, PERSONAS_FILE, PersonaError, PersonaStore

SCREEN = Path(__file__).parent / "screen"
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-cache",
}


def create_app(
    runs_folder: Path, settings_file: Path = SETTINGS_FILE,
    make_client=ModelClient, find_models=list_models, personas_file: Path = PERSONAS_FILE,
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    store = PersonaStore(personas_file)
    runs = RunManager(runs_folder, make_client, store)

    # Sites open in other tabs must not be able to read runs or start them.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def guard(request: Request, call_next):
        sender = request.headers.get("origin")
        if sender and urlsplit(sender).netloc != request.headers.get("host"):
            return JSONResponse({"error": "Bu istek başka bir siteden geldi."}, 403)
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    @app.exception_handler(StartError)
    @app.exception_handler(PersonaError)
    def start_error(_, e):
        return JSONResponse({"error": str(e)}, 400)

    @app.exception_handler(ConfigError)
    def config_error(_, e):
        return JSONResponse({"error": f"Ayar dosyası okunamadı ({settings_file.name}): {e}"}, 400)

    @app.exception_handler(RequestValidationError)
    def invalid(_, e):
        return JSONResponse({"error": "Gönderilen bilgiler eksik ya da hatalı."}, 400)

    @app.exception_handler(Busy)
    def busy(_, e):
        return JSONResponse({"error": "Şu anda başka bir deneme sürüyor. Bitmesini bekle ya da durdur."}, 409)

    def ollama_url(own: Settings) -> str:
        return own.base_url if own.provider == "ollama" else BASE_URLS["ollama"]

    def pick(given: RunInput) -> Settings:
        own = load_settings(settings_file)
        if (given.provider, given.model) == (own.provider, own.model):
            chosen = own
        elif given.provider == "ollama":
            chosen = Settings("ollama", given.model, ollama_url(own))
        else:
            raise StartError(f"Bu model ayar dosyasında yok ({settings_file.name}).")
        if chosen.provider == "ollama":
            found = find_models(chosen.base_url)
            if found is None:
                raise StartError("Ollama çalışmıyor. Ollama uygulamasını aç ve yeniden dene.")
            if chosen.model not in found:
                raise StartError(f"Model bilgisayarında yok. Terminalde çalıştır: ollama pull {chosen.model}")
        return chosen

    def begin(given: RunInput):
        given = clean_input(given)
        return JSONResponse({"id": runs.start(given, pick(given))}, 201)

    @app.get("/api/setup")
    def setup():
        own = load_settings(settings_file)
        found = find_models(ollama_url(own))
        choices = [own] + [
            Settings("ollama", name, ollama_url(own)) for name in found or []
            if (own.provider, own.model) != ("ollama", name)
        ]
        return {
            "ollama_running": found is not None,
            "models": [
                {
                    "provider": s.provider, "model": s.model, "tested": s.tested,
                    "leaves_computer": s.leaves_computer, "selected": s is own,
                }
                for s in choices
            ],
        }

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
        return run or JSONResponse({"error": "Bu deneme bulunamadı."}, 404)

    @app.post("/api/runs/{run_id}/repeat")
    def repeat(run_id: str):
        run = runs.get(run_id)
        if not run:
            return JSONResponse({"error": "Bu deneme bulunamadı."}, 404)
        return begin(RunInput(
            **{k: run[k] for k in ("url", "task", "sign", "provider", "model", "size") if k in run},
            personas=tuple(run["chosen"]),
        ))

    @app.post("/api/runs/{run_id}/stop")
    def stop(run_id: str):
        if runs.stop(run_id):
            return {}
        return JSONResponse({"error": "Bu deneme zaten bitmiş."}, 409)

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
