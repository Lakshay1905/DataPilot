"""
DataPilot :: Database connection management.

Two separate SQLAlchemy engines are exposed on purpose:

- `get_app_engine()`   -> owner/ETL credentials. Used ONLY by setup and
                          pipeline scripts (schema creation, data loading,
                          metadata extraction). Never used to run
                          LLM-generated SQL.
- `get_readonly_engine()` -> read-only DB role. This is the ONLY engine
                          the AI query layer (Phase 2) is allowed to use
                          to execute generated SQL. The role itself
                          physically cannot INSERT/UPDATE/DELETE/DDL
                          (see database/schema/04_readonly_role.sql), and
                          every connection additionally sets a
                          statement_timeout as defense in depth.

Both engines are created lazily and cached (one engine per process).
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine

from config.settings import DB
from config.logging_config import get_logger

log = get_logger(__name__)

_app_engine: Engine | None = None
_readonly_engine: Engine | None = None


def _make_engine(readonly: bool) -> Engine:
    dsn = DB.dsn(readonly=readonly)
    engine = create_engine(
        dsn,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_session_guards(dbapi_conn, _record):  # noqa: ANN001
        cursor = dbapi_conn.cursor()
        cursor.execute(f"SET statement_timeout = {DB.statement_timeout_ms}")
        if readonly:
            # Extra defense in depth beyond the role-level grants: even if
            # someone pointed this engine at a different role by mistake,
            # force the session itself to reject writes.
            cursor.execute("SET default_transaction_read_only = on")
        cursor.close()

    return engine


def get_app_engine() -> Engine:
    """Owner-privileged engine. Setup/pipeline scripts only."""
    global _app_engine
    if _app_engine is None:
        _app_engine = _make_engine(readonly=False)
        log.info("Initialized app (owner) DB engine")
    return _app_engine


def get_readonly_engine() -> Engine:
    """Read-only engine. The ONLY engine the AI layer may execute SQL on."""
    global _readonly_engine
    if _readonly_engine is None:
        _readonly_engine = _make_engine(readonly=True)
        log.info("Initialized read-only DB engine")
    return _readonly_engine


@contextmanager
def readonly_connection() -> Iterator:
    engine = get_readonly_engine()
    with engine.connect() as conn:
        yield conn


@contextmanager
def app_connection() -> Iterator:
    engine = get_app_engine()
    with engine.connect() as conn:
        yield conn


def check_connectivity() -> dict:
    """Quick health check for both roles. Used by the UI's Overview page."""
    result = {"app": False, "readonly": False, "error": None}
    try:
        with app_connection() as conn:
            conn.exec_driver_sql("SELECT 1")
        result["app"] = True
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"app engine: {exc}"
        log.error("App engine connectivity check failed: %s", exc)

    try:
        with readonly_connection() as conn:
            conn.exec_driver_sql("SELECT 1")
        result["readonly"] = True
    except Exception as exc:  # noqa: BLE001
        result["error"] = (result["error"] or "") + f" | readonly engine: {exc}"
        log.error("Readonly engine connectivity check failed: %s", exc)

    return result
