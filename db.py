"""Oracle connectivity helpers for the FAM MCP server.

Connection settings are read from environment variables so no credentials are
committed to source. See .env.example for the supported variables.
"""

from __future__ import annotations

import getpass
import os
from functools import lru_cache
from pathlib import Path

import oracledb

_SQL_DIR = Path(__file__).resolve().parent / "sql"


class ConfigError(RuntimeError):
    """Raised when required connection configuration is missing."""


def connect() -> oracledb.Connection:
    """Open an Oracle connection using env-var credentials (thin mode)."""
    user = os.environ.get("FAM_DB_USER")
    password = os.environ.get("FAM_DB_PASSWORD")
    dsn = os.environ.get("FAM_DB_DSN")

    missing = [
        name
        for name, value in (
            ("FAM_DB_USER", user),
            ("FAM_DB_PASSWORD", password),
            ("FAM_DB_DSN", dsn),
        )
        if not value
    ]
    if missing:
        raise ConfigError(
            "Missing required environment variable(s): " + ", ".join(missing)
        )

    return oracledb.connect(user=user, password=password, dsn=dsn)


def resolve_app_user(app_user: str | None) -> str:
    """Resolve the effective app_user: explicit arg, then env, then OS user."""
    return app_user or os.environ.get("FAM_DEFAULT_APP_USER") or getpass.getuser()


@lru_cache(maxsize=None)
def load_sql(filename: str) -> str:
    """Read a .sql file from the sql/ directory (cached)."""
    path = _SQL_DIR / filename
    return path.read_text(encoding="utf-8")
