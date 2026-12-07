"""Print a local HS256 JWT for testing /docs or curl against the Forecast API."""
import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
import jwt


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", default="operator", choices=["operator", "planner", "engineer", "admin"])
    parser.add_argument("--sub", default="local-operator")
    args = parser.parse_args()

    secret = os.getenv("JWT_SECRET")
    if not secret:
        sys.exit("Set JWT_SECRET before generating a development token")
    token = jwt.encode(
        {"sub": args.sub, "role": args.role, "exp": datetime.now(timezone.utc) + timedelta(hours=8)},
        secret,
        algorithm="HS256",
    )
    print(token)


if __name__ == "__main__":
    main()
