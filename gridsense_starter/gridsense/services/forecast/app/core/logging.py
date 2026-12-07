"""Structured JSON request logging and lightweight Prometheus metrics."""
import json
import logging
import threading
import time
from collections import defaultdict
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("gridsense.forecast")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO)

_LOCK = threading.Lock()
_REQUEST_COUNTS: dict[tuple[str, str, int], int] = defaultdict(int)
_REQUEST_DURATION_SUM: dict[tuple[str, str], float] = defaultdict(float)
_REQUEST_DURATION_COUNT: dict[tuple[str, str], int] = defaultdict(int)


def record_metric(method: str, path: str, status: int, duration_s: float) -> None:
    """Record per-route HTTP count and duration thread-safely."""
    with _LOCK:
        _REQUEST_COUNTS[(method, path, status)] += 1
        _REQUEST_DURATION_SUM[(method, path)] += duration_s
        _REQUEST_DURATION_COUNT[(method, path)] += 1


def render_prometheus_metrics(model_version: str = "unknown") -> str:
    """Render metrics in Prometheus text exposition format."""
    lines = [
        "# HELP forecast_http_requests_total Total HTTP requests handled by forecast service",
        "# TYPE forecast_http_requests_total counter",
    ]
    with _LOCK:
        for (method, path, status), count in sorted(_REQUEST_COUNTS.items()):
            lines.append(
                f'forecast_http_requests_total{{method="{method}",path="{path}",status="{status}"}} {count}'
            )
        lines.extend([
            "# HELP forecast_http_request_duration_seconds_sum Total HTTP request duration in seconds",
            "# TYPE forecast_http_request_duration_seconds_sum counter",
        ])
        for (method, path), total in sorted(_REQUEST_DURATION_SUM.items()):
            lines.append(
                f'forecast_http_request_duration_seconds_sum{{method="{method}",path="{path}"}} {total:.6f}'
            )
        lines.extend([
            "# HELP forecast_http_request_duration_seconds_count Count of timed HTTP requests",
            "# TYPE forecast_http_request_duration_seconds_count counter",
        ])
        for (method, path), count in sorted(_REQUEST_DURATION_COUNT.items()):
            lines.append(
                f'forecast_http_request_duration_seconds_count{{method="{method}",path="{path}"}} {count}'
            )
    lines.extend([
        "# HELP forecast_active_model_info Active model version label (1 = loaded)",
        "# TYPE forecast_active_model_info gauge",
        f'forecast_active_model_info{{model_version="{model_version}"}} 1',
    ])
    return "\n".join(lines) + "\n"


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Emit structured JSON log line and update Prometheus metrics per request."""

    async def dispatch(self, request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        duration_s = time.perf_counter() - start
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        record_metric(request.method, route_path, response.status_code, duration_s)
        logger.info(
            json.dumps(
                {
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round(duration_s * 1000, 2),
                    "request_id": getattr(request.state, "request_id", ""),
                },
                separators=(",", ":"),
            )
        )
        return response
