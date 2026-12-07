"""Create Argon2id password hashes for local Platform user configuration."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError

hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=2)


def hash_user_config(raw: str) -> str:
    """Migrate legacy local password entries to hashes without printing passwords."""
    try:
        users = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("PLATFORM_USERS_JSON is not valid JSON") from exc
    if not isinstance(users, dict) or not users:
        raise ValueError("PLATFORM_USERS_JSON must be a non-empty username map")

    converted: dict[str, dict[str, str]] = {}
    for username, entry in users.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("role"), str):
            raise ValueError(f"Invalid user entry: {username}")
        if isinstance(entry.get("password_hash"), str):
            try:
                hasher.check_needs_rehash(entry["password_hash"])
            except InvalidHashError as exc:
                raise ValueError(f"User {username} has an invalid Argon2 hash") from exc
            password_hash = entry["password_hash"]
        elif isinstance(entry.get("password"), str) and entry["password"]:
            password_hash = hasher.hash(entry["password"])
        else:
            raise ValueError(f"User {username} needs password_hash or a local password to migrate")
        converted[username] = {"password_hash": password_hash, "role": entry["role"]}
    return json.dumps(converted, separators=(",", ":"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--migrate-env", action="store_true", help="Hash plaintext password values in PLATFORM_USERS_JSON")
    args = parser.parse_args()
    if args.migrate_env:
        raw = os.getenv("PLATFORM_USERS_JSON", "")
        print(hash_user_config(raw))
        return
    password = getpass.getpass("Password to hash: ")
    if not password:
        raise SystemExit("Password cannot be empty")
    print(hasher.hash(password))


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from exc
