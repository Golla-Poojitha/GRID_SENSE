"""Print a local HS256 JWT signed with JWT_SECRET from .env (dev/testing only)."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core import config


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a dev JWT for GridSense Knowledge API")
    parser.add_argument("--sub", default="dev-engineer")
    parser.add_argument("--role", default="engineer", choices=["operator", "engineer", "planner", "admin"])
    parser.add_argument("--hours", type=int, default=8)
    args = parser.parse_args()

    if not config.JWT_SECRET:
        raise SystemExit("JWT_SECRET is empty. Set it in gridsense/.env first.")

    payload = {
        "sub": args.sub,
        "role": args.role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=args.hours),
    }
    print(jwt.encode(payload, config.JWT_SECRET, algorithm="HS256"))


if __name__ == "__main__":
    main()
