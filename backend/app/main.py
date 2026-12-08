import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import routes_batches, routes_core, routes_exports, routes_media, routes_products
from .api.rate_limit import RateLimitMiddleware
from .config import get_settings
from .db import init_db

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("ame")


def create_app() -> FastAPI:
    s = get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db()
        try:
            from .services.storage import get_storage

            get_storage().ensure_ready()
        except Exception:
            log.exception("Storage not ready")
        yield

    app = FastAPI(title=s.app_name, version="1.0.0", lifespan=lifespan)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )
    for r in (routes_core, routes_batches, routes_products, routes_exports, routes_media):
        app.include_router(r.router)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("Unhandled error on %s", request.url.path)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    return app


app = create_app()
