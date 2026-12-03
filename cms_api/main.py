import logging
import mimetypes

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, editorial, integrations
from .config import Settings
from .db import Database

mimetypes.add_type("image/webp", ".webp")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(
        title="WebAPIs · CMS", version="1.0.0",
        description="Contrato REST administrativo para blog, landing, generación y analíticas.",
    )
    app.state.settings = settings
    app.state.db = Database(settings.database_url)

    @app.middleware("http")
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.exception_handler(psycopg.Error)
    async def database_error(request: Request, exc: psycopg.Error):
        if isinstance(exc, psycopg.errors.SerializationFailure):
            return JSONResponse({"detail": "Otra operación modificó el contenido. Reintenta."}, status_code=409)
        logging.getLogger(__name__).error("Fallo de PostgreSQL (%s)", type(exc).__name__)
        return JSONResponse({"detail": "No se pudo acceder a los datos. Inténtalo de nuevo."}, status_code=503)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errors = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
        return JSONResponse({"detail": errors}, status_code=422)

    @app.get("/health", tags=["Operación"])
    def health():
        with app.state.db.connect() as conn:
            if conn.execute("SELECT to_regclass('public.blogs') AS relation").fetchone()["relation"] is None:
                raise HTTPException(503, "Aplica las migraciones del CMS.")
        return {"status": "ok"}

    prefix = "/api/v1"
    app.include_router(auth.router, prefix=prefix)
    common_errors = {
        401: {"description": "Sesión ausente o vencida"},
        403: {"description": "Origen o CSRF inválido"},
        404: {"description": "Recurso inexistente"},
        409: {"description": "Conflicto con el estado actual"},
    }
    app.include_router(editorial.router, prefix=prefix, responses=common_errors)
    for router in (integrations.router, integrations.metrics_router):
        app.include_router(router, prefix=prefix, responses={
            **common_errors,
            502: {"description": "Falló un servicio vecino"},
            504: {"description": "El servicio vecino excedió el tiempo de espera"},
        })
    if settings.publisher == "local":
        settings.publication_dir.mkdir(parents=True, exist_ok=True)
        app.mount("/published", StaticFiles(directory=settings.publication_dir, html=True), name="published")
    return app


app = create_app()
