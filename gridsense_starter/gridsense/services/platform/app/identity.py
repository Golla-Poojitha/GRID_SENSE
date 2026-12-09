"""Persistent Platform users and roles backed by the local PostgreSQL database."""

from __future__ import annotations

import os
import re
from typing import Any

import psycopg
from fastapi import HTTPException
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from app.security import BASE_ROLE_PERMISSIONS, configured_users, password_hasher

ROLE_NAME = re.compile(r"^[a-z][a-z0-9_-]{2,31}$")
USERNAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@-]{2,63}$")


def _connection():
    dsn = os.getenv("DATABASE_URL", "")
    if not dsn:
        raise HTTPException(status_code=503, detail={"code": "database_not_configured", "message": "Database is not configured"})
    try:
        return psycopg.connect(dsn, connect_timeout=3)
    except psycopg.OperationalError as exc:
        raise HTTPException(status_code=503, detail={"code": "database_unavailable", "message": "Database is not ready"}) from exc


def bootstrap_identity() -> None:
    """Create built-in roles and seed configured Argon2 accounts without overwriting users."""
    users = configured_users()
    with _connection() as connection:
        for role_name, permissions in BASE_ROLE_PERMISSIONS.items():
            connection.execute(
                """INSERT INTO platform.roles (name, base_role, permissions, is_builtin)
                   VALUES (%s, %s, %s, TRUE)
                   ON CONFLICT (name) DO UPDATE SET base_role = EXCLUDED.base_role,
                     permissions = EXCLUDED.permissions WHERE platform.roles.is_builtin""",
                (role_name, role_name, sorted(permissions)),
            )
        for username, entry in users.items():
            connection.execute(
                """INSERT INTO platform.users (username, password_hash, role_name)
                   VALUES (%s, %s, %s) ON CONFLICT (username) DO NOTHING""",
                (username, entry["password_hash"], entry["role"]),
            )


def create_user(username: str, password: str, role_name: str) -> dict[str, str]:
    if not USERNAME.fullmatch(username):
        raise HTTPException(status_code=422, detail={"code": "invalid_username", "message": "Use 3–64 letters, digits, dots, underscores, @, or hyphens"})
    if len(password) < 12:
        raise HTTPException(status_code=422, detail={"code": "weak_password", "message": "Password must be at least 12 characters"})
    password_hash = password_hasher.hash(password)
    try:
        with _connection() as connection:
            connection.execute(
                "INSERT INTO platform.users (username, password_hash, role_name) VALUES (%s, %s, %s)",
                (username, password_hash, role_name),
            )
            role = connection.execute(
                "SELECT base_role, permissions FROM platform.roles WHERE name = %s", (role_name,)
            ).fetchone()
            if role is None:
                raise HTTPException(status_code=422, detail={"code": "unknown_role", "message": "Selected role does not exist"})
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail={"code": "username_exists", "message": "Username is already registered"}) from exc
    except ForeignKeyViolation as exc:
        raise HTTPException(status_code=422, detail={"code": "unknown_role", "message": "Selected role does not exist"}) from exc
    return {"username": username, "role": role[0], "role_name": role_name}


def create_role(name: str, base_role: str, permissions: list[str]) -> dict[str, Any]:
    if not ROLE_NAME.fullmatch(name):
        raise HTTPException(status_code=422, detail={"code": "invalid_role_name", "message": "Role names must be 3–32 lowercase letters, digits, underscores, or hyphens"})
    if base_role not in BASE_ROLE_PERMISSIONS:
        raise HTTPException(status_code=422, detail={"code": "invalid_base_role", "message": "Choose a supported base role"})
    if len(permissions) != len(set(permissions)):
        raise HTTPException(status_code=422, detail={"code": "duplicate_permission", "message": "Permissions must be unique"})
    unsupported = set(permissions) - BASE_ROLE_PERMISSIONS[base_role]
    if unsupported:
        raise HTTPException(status_code=422, detail={"code": "permission_escalation", "message": "A custom role cannot exceed its selected base role"})
    try:
        with _connection() as connection:
            connection.execute(
                """INSERT INTO platform.roles (name, base_role, permissions, is_builtin)
                   VALUES (%s, %s, %s, FALSE)""",
                (name, base_role, sorted(permissions)),
            )
    except UniqueViolation as exc:
        raise HTTPException(status_code=409, detail={"code": "role_exists", "message": "Role name already exists"}) from exc
    return {"name": name, "base_role": base_role, "permissions": sorted(permissions), "is_builtin": False}


def delete_role(name: str) -> dict[str, Any]:
    if not ROLE_NAME.fullmatch(name):
        raise HTTPException(status_code=422, detail={"code": "invalid_role_name", "message": "Invalid role name"})
    try:
        with _connection() as connection:
            role = connection.execute(
                "SELECT is_builtin FROM platform.roles WHERE name = %s",
                (name,),
            ).fetchone()
            if role is None:
                raise HTTPException(status_code=404, detail={"code": "role_not_found", "message": "Role was not found"})
            if role[0]:
                raise HTTPException(status_code=409, detail={"code": "builtin_role_protected", "message": "Default system roles cannot be deleted"})
            assigned = connection.execute(
                "SELECT count(*) FROM platform.users WHERE role_name = %s",
                (name,),
            ).fetchone()
            if assigned and assigned[0] > 0:
                raise HTTPException(
                    status_code=409,
                    detail={"code": "role_in_use", "message": "This role is still assigned to one or more users"},
                )
            connection.execute("DELETE FROM platform.roles WHERE name = %s AND NOT is_builtin", (name,))
    except ForeignKeyViolation as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "role_in_use", "message": "This role is still assigned to one or more users"},
        ) from exc
    return {"name": name, "deleted": True}


def list_roles() -> list[dict[str, Any]]:
    with _connection() as connection:
        rows = connection.execute(
            "SELECT name, base_role, permissions, is_builtin, created_at FROM platform.roles ORDER BY is_builtin DESC, name"
        ).fetchall()
    return [
        {"name": name, "base_role": base_role, "permissions": permissions, "is_builtin": is_builtin,
         "created_at": created_at.isoformat()}
        for name, base_role, permissions, is_builtin, created_at in rows
    ]


def list_users() -> list[dict[str, Any]]:
    with _connection() as connection:
        rows = connection.execute(
            """SELECT u.username, r.name, r.base_role, u.is_active, u.created_at
               FROM platform.users u JOIN platform.roles r ON r.name = u.role_name
               ORDER BY u.username"""
        ).fetchall()
    return [
        {"username": username, "role_name": role_name, "role": base_role,
         "is_active": is_active, "created_at": created_at.isoformat()}
        for username, role_name, base_role, is_active, created_at in rows
    ]


def login_record(username: str) -> tuple[str, str, str, list[str]] | None:
    with _connection() as connection:
        row = connection.execute(
            """SELECT u.password_hash, u.role_name, r.base_role, r.permissions
               FROM platform.users u JOIN platform.roles r ON r.name = u.role_name
               WHERE u.username = %s AND u.is_active""",
            (username,),
        ).fetchone()
    return (row[0], row[1], row[2], row[3]) if row else None


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except Exception:
        return False

