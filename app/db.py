"""Handwritten-SQL data access layer.

Supports two dialects behind one tiny API:
  * postgres  -> psycopg2 (production / Docker)
  * sqlite    -> stdlib sqlite3 (tests / zero-dependency local dev)

Conventions used by every caller in this codebase:
  * SQL is written with ``?`` placeholders; translated to ``%s`` for psycopg2.
  * Rows are returned as plain ``dict``s.
  * Transactions are explicit: ``BEGIN`` / ``COMMIT`` / ``ROLLBACK`` via the
    :func:`transaction` context manager (guarantees rollback on any exception).
  * ``INSERT ... RETURNING id`` is used for last-id retrieval on both dialects.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator, Sequence
from urllib.parse import unquote, urlparse

from app import config

Row = dict[str, Any]


def dialect() -> str:
    url = config.DATABASE_URL
    if url.startswith("postgres"):
        return "postgres"
    if url.startswith("sqlite"):
        return "sqlite"
    raise RuntimeError(f"Unsupported DATABASE_URL scheme: {url!r}")


def is_postgres() -> bool:
    return dialect() == "postgres"


def connect() -> sqlite3.Connection | Any:
    """Open a connection in autocommit mode (transactions are explicit)."""
    url = config.DATABASE_URL
    if url.startswith("sqlite"):
        path = url.removeprefix("sqlite:///")
        conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn
    import psycopg2

    conn = psycopg2.connect(url)
    conn.autocommit = True
    return conn


def _translate(sql: str) -> str:
    return sql.replace("?", "%s") if is_postgres() else sql


def _run(conn: Any, sql: str, params: Sequence[Any] = ()) -> Any:
    cursor = conn.cursor()
    cursor.execute(_translate(sql), tuple(params))
    return cursor


def _rows(cursor: Any) -> list[Row]:
    columns = [d[0] for d in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def query(sql: str, params: Sequence[Any] = (), conn: Any | None = None) -> list[Row]:
    """Run a SELECT and return all rows as dicts."""
    if conn is not None:
        return _rows(_run(conn, sql, params))
    conn = connect()
    try:
        return _rows(_run(conn, sql, params))
    finally:
        conn.close()


def query_one(sql: str, params: Sequence[Any] = (), conn: Any | None = None) -> Row | None:
    rows = query(sql, params, conn)
    return rows[0] if rows else None


def scalar(sql: str, params: Sequence[Any] = (), conn: Any | None = None) -> Any:
    row = query_one(sql, params, conn)
    return next(iter(row.values())) if row else None


def execute(sql: str, params: Sequence[Any] = (), conn: Any | None = None) -> int:
    """Run a write statement outside a transaction; returns rowcount."""
    own = conn is None
    conn = conn or connect()
    try:
        cursor = _run(conn, sql, params)
        return cursor.rowcount
    finally:
        if own:
            conn.close()


def insert_returning_id(sql: str, params: Sequence[Any] = (), conn: Any | None = None) -> int:
    """Execute an ``INSERT ... RETURNING id`` and fetch the new id."""
    own = conn is None
    conn = conn or connect()
    try:
        cursor = _run(conn, sql, params)
        return int(cursor.fetchone()[0])
    finally:
        if own:
            conn.close()


@contextmanager
def transaction() -> Iterator[Any]:
    """Explicit transaction: COMMIT on success, ROLLBACK on any exception."""
    conn = connect()
    try:
        _run(conn, "BEGIN")
        try:
            yield conn
            _run(conn, "COMMIT")
        except BaseException:
            _run(conn, "ROLLBACK")
            raise
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Dialect helpers (the only place SQL text varies between engines)
# --------------------------------------------------------------------------

def ilike(column: str) -> str:
    """Case-insensitive LIKE (Postgres has ILIKE; SQLite LIKE is CI already)."""
    return f"{column} ILIKE ?" if is_postgres() else f"{column} LIKE ?"


def for_update(prefix: str = "") -> str:
    """Row-level lock suffix — Postgres only (SQLite serializes writers anyway).

    Usage: ``f"SELECT ... FROM stock WHERE ... {db.for_update('ORDER BY product_id')}"`
    """
    if not is_postgres():
        return ""
    return f" {prefix} FOR UPDATE" if prefix else " FOR UPDATE"


def date_expr(column: str) -> str:
    """Truncate a timestamp to a date, as a SQL expression."""
    return f"TO_CHAR({column}, 'YYYY-MM-DD')" if is_postgres() else f"date({column})"


def normalize_number(value: Any) -> Any:
    """Decimal (Postgres NUMERIC) -> float for JSON responses; pass through otherwise."""
    from decimal import Decimal

    if isinstance(value, Decimal):
        return float(value)
    if value is None:
        return 0.0
    return value


def truncate_number(value: Any) -> float:
    return round(float(normalize_number(value)), 2)
