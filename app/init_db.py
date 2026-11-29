"""CLI: apply the schema — used by the Docker entrypoint (``python -m app.init_db``)."""
from __future__ import annotations

from app import db, schema

if __name__ == "__main__":
    dialect = db.dialect()
    count = schema.create_schema(dialect)
    print(f"Schema applied: {count} statements ({dialect})")
