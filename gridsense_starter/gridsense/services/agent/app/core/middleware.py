"""X-Request-ID on every request/response + simple counters for /metrics."""
import logging
import time
import uuid
from collections import Counter

from fastapi import FastAPI, Request

from app.core.logging import log_event

METRICS: Counter = Counter()
log = logging.getLogger("agent.http")


def install_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id_and_metrics(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = rid
        t0 = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        METRICS[f'http_requests_total{{status="{response.status_code}"}}'] += 1
        elapsed = time.perf_counter() - t0
        METRICS["http_request_seconds_sum"] += elapsed
        log_event(log, "request", request_id=rid, method=request.method, path=request.url.path,
                  status=response.status_code, duration_ms=round(elapsed * 1000, 1))
        return response
