import json, logging, time
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("gridsense.anomaly")
logging.basicConfig(level=logging.INFO)

class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        logger.info(json.dumps({"method": request.method, "path": request.url.path,
            "status": response.status_code, "duration_ms": round((time.perf_counter()-start)*1000, 2),
            "request_id": getattr(request.state, "request_id", "")}, separators=(",", ":")))
        return response
