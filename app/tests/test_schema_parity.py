"""sql/schema.sql must be the exact rendering of app/schema.py (single source of truth)."""
from __future__ import annotations

import pathlib

from app import schema

SCHEMA_FILE = pathlib.Path(__file__).resolve().parents[2] / "sql" / "schema.sql"


def test_schema_file_matches_generator() -> None:
    on_disk = SCHEMA_FILE.read_text(encoding="utf-8")
    assert on_disk == schema.render_schema_script("postgres"), (
        "sql/schema.sql is stale — regenerate with: "
        "set PYTHONUTF8=1 && python -m app.schema postgres > sql/schema.sql"
    )


def test_every_index_has_a_rationale() -> None:
    for sql, rationale in schema.statements("postgres"):
        assert rationale.strip(), f"missing rationale for: {sql[:60]}"
        if "INDEX" in sql:
            assert len(rationale) > 20, f"rationale too vague for: {sql[:60]}"
