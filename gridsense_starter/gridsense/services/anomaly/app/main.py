from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.api.v1.anomalies import router as anomalies_router
from app.api.v1.health import router as health_router
from app.core.errors import http_error, validation_error, unexpected_error
from app.core.logging import RequestLoggingMiddleware
from app.core.request_id import RequestIdMiddleware

def create_app():
    @asynccontextmanager
    async def lifespan(app):
        app.state.model = app.state.model_info = app.state.scores = app.state.features = None
        try:
            from app.core import config
            from app.repositories.model_store import load_champion, load_version
            if (config.MODEL_DIR / "champion.txt").is_file():
                app.state.model, app.state.model_info = load_champion()
            elif config.ANOMALY_MODEL_VERSION:
                app.state.model, app.state.model_info = load_version(config.ANOMALY_MODEL_VERSION)
            else:
                app.state.model, app.state.model_info = load_champion()
        except Exception:
            app.state.model = None
        try:
            from app.repositories.scores_repo import ScoresRepository
            app.state.scores, app.state.features = ScoresRepository().latest()
        except Exception:
            app.state.scores = app.state.features = None
        yield
    app = FastAPI(title="GridSense Anomaly Service", version="1.0.0", lifespan=lifespan)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(Exception, unexpected_error)
    app.include_router(anomalies_router)
    app.include_router(health_router)
    return app

app = create_app()
