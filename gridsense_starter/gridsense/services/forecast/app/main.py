"""FastAPI application factory with lifespan artifact loading and uniform handlers."""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.forecast import router as forecast_router
from app.api.v1.health import router as health_router
from app.core.errors import register_error_handlers
from app.core.logging import RequestLoggingMiddleware
from app.core.request_id import RequestIdMiddleware
from app.repositories.clean_repo import CleanDataRepository, resolve_as_of
from app.repositories.forecast_repo import ForecastRepository
from app.repositories.model_store import load_bundle


def create_app() -> FastAPI:
    """Create and configure the GridSense Forecast FastAPI application."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.bundle = None
        app.state.forecasts_df = None
        app.state.errors_df = None
        app.state.feeders_df = None
        app.state.clean_load_df = None
        app.state.as_of = None

        try:
            app.state.bundle = load_bundle()
        except Exception:
            app.state.bundle = None

        try:
            clean_repo = CleanDataRepository()
            app.state.feeders_df = clean_repo.load_feeders()
            app.state.clean_load_df = clean_repo.load_clean_load()
            app.state.as_of = resolve_as_of(app.state.clean_load_df)
        except Exception:
            pass

        try:
            f_repo = ForecastRepository()
            app.state.forecasts_df = f_repo.load_forecasts()
            app.state.errors_df = f_repo.load_forecast_errors()
        except Exception:
            pass

        yield

        app.state.bundle = None

    app = FastAPI(
        title="GridSense Forecast Service",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    register_error_handlers(app)
    app.include_router(forecast_router)
    app.include_router(health_router)
    return app


app = create_app()
