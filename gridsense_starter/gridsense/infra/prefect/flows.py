"""Small, local-only Prefect flow for checking Platform dependency readiness."""

from __future__ import annotations

import json
import os
from urllib.request import urlopen

from prefect import flow, task


@task(retries=2, retry_delay_seconds=5)
def check_platform_readiness() -> dict[str, str]:
    url = os.getenv("PLATFORM_READY_URL", "http://platform-api:8000/ready")
    with urlopen(url, timeout=5) as response:
        payload = json.loads(response.read().decode("utf-8"))
        if response.status != 200 or payload.get("status") != "ready":
            raise RuntimeError("Platform API dependencies are not ready")
        return payload


@flow(name="gridsense-platform-readiness", log_prints=True)
def platform_readiness() -> dict[str, str]:
    result = check_platform_readiness()
    print(f"Platform readiness: {result.get('status')}")
    return result
