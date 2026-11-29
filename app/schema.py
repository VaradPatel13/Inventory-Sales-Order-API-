"""Schema definitions — one source of truth for DDL + index rationale.

Every statement carries a rationale string so ``sql/schema.sql`` (the canonical
Postgres artifact) and ``docs/SCHEMA_RATIONALE.md`` stay explainable, and a
parity test guarantees the file matches this module.

Run ``python -m app.schema > sql/schema.sql`` to regenerate the file.
"""
from __future__ import annotations

from typing import Iterable

# (sql, rationale) — sql must be dialect-neutral except for the id primary key.
_ID_PG = "id SERIAL PRIMARY KEY"
_ID_SQLITE = "id INTEGER PRIMARY KEY AUTOINCREMENT"


def _statements(dialect: str) -> list[tuple[str, str]]:
    if dialect not in {"postgres", "sqlite"}:
        raise ValueError(f"unknown dialect: {dialect}")
    id_col = _ID_PG if dialect == "postgres" else _ID_SQLITE

    return [
        (
            f"""CREATE TABLE IF NOT EXISTS users (
    {id_col},
    email VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(120) NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
)""",
            "Login accounts for JWT auth, stored separately from CRM customers.",
        ),
        (
            f"""CREATE TABLE IF NOT EXISTS customers (
    {id_col},
    name VARCHAR(120) NOT NULL,
    email VARCHAR(255),
    phone VARCHAR(40),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
)""",
            "CRM entity referenced by orders.",
        ),
        (
            f"""CREATE TABLE IF NOT EXISTS products (
    {id_col},
    sku VARCHAR(64) NOT NULL,
    name VARCHAR(200) NOT NULL,
    price NUMERIC(10, 2) NOT NULL CHECK (price >= 0),
    description TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
)""",
            "Catalog. Money is NUMERIC(10,2), never float, so totals never drift.",
        ),
        (
            """CREATE TABLE IF NOT EXISTS stock (
    product_id INTEGER NOT NULL PRIMARY KEY
        REFERENCES products(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    low_stock_threshold INTEGER NOT NULL DEFAULT 10 CHECK (low_stock_threshold >= 0),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
)""",
            "One stock row per product (PK = product_id) — 1:1 join is an index seek, "
            "and CHECK guarantees quantity can never go negative at rest.",
        ),
        (
            f"""CREATE TABLE IF NOT EXISTS orders (
    {id_col},
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
    status VARCHAR(16) NOT NULL DEFAULT 'confirmed'
        CHECK (status IN ('confirmed', 'cancelled')),
    total_amount NUMERIC(10, 2) NOT NULL CHECK (total_amount >= 0),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cancelled_at TIMESTAMP
)""",
            "Order header. total_amount is a snapshot at placement time so later "
            "price changes never rewrite history.",
        ),
        (
            f"""CREATE TABLE IF NOT EXISTS order_items (
    {id_col},
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(10, 2) NOT NULL CHECK (unit_price >= 0),
    UNIQUE (order_id, product_id)
)""",
            "Line items. unit_price snapshots the price at purchase; "
            "UNIQUE(order_id, product_id) blocks duplicate lines per order.",
        ),
        # ---------------- indexes (each with rationale) ----------------
        (
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users (email)",
            "Login looks up by email on every /auth/login — unique index makes the "
            "lookup O(log n) and rejects duplicate accounts at the DB level.",
        ),
        (
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_customers_email ON customers (email)",
            "Prevents duplicate customer records; speeds email lookups/filters.",
        ),
        (
            "CREATE INDEX IF NOT EXISTS idx_customers_name ON customers (name)",
            "Customer list search filters/sorts by name.",
        ),
        (
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_products_sku ON products (sku)",
            "SKU is the business key: uniqueness enforced by the DB (race-proof), "
            "and product-by-SKU lookups become index seeks.",
        ),
        (
            "CREATE INDEX IF NOT EXISTS idx_products_name ON products (name)",
            "Catalog search/sort by name (prefix scans).",
        ),
        (
            "CREATE INDEX IF NOT EXISTS idx_orders_customer_created "
            "ON orders (customer_id, created_at)",
            "Composite index matches the two hottest order queries: per-customer "
            "history (`WHERE customer_id = ?` + time order) and the "
            "revenue-by-customer report grouping.",
        ),
        (
            "CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders (created_at)",
            "Daily-sales report groups/filters by date range — without this the "
            "aggregate full-scans orders.",
        ),
        (
            "CREATE INDEX IF NOT EXISTS idx_order_items_order_id "
            "ON order_items (order_id)",
            "Order detail join: fetch line items for one order without scanning.",
        ),
        (
            "CREATE INDEX IF NOT EXISTS idx_order_items_product_id "
            "ON order_items (product_id)",
            "Sales-by-product aggregation joins order_items to products on "
            "product_id — index-only probes instead of a hash of the whole table.",
        ),
    ]


def statements(dialect: str) -> list[tuple[str, str]]:
    return _statements(dialect)


def ddl_only(dialect: str) -> Iterable[str]:
    return [sql for sql, _ in _statements(dialect)]


def render_schema_script(dialect: str) -> str:
    """Render commented DDL — this is exactly what sql/schema.sql contains."""
    header = (
        "-- Inventory & Sales Order API — canonical schema\n"
        f"-- Dialect: {'PostgreSQL' if dialect == 'postgres' else 'SQLite'}\n"
        "-- Generated from app/schema.py (parity enforced by tests/test_schema_parity.py)\n"
        "-- Regenerate: python -m app.schema > sql/schema.sql\n"
    )
    blocks = []
    for sql, rationale in _statements(dialect):
        comment = "\n".join(f"-- {line}" for line in _wrap(rationale, 92))
        blocks.append(f"{comment}\n{sql};")
    return header + "\n\n" + "\n\n".join(blocks) + "\n"


def create_schema(dialect: str, conn=None) -> int:
    from app import db

    own = conn is None
    conn = conn or db.connect()
    try:
        for sql in ddl_only(dialect):
            db._run(conn, sql, ())
        return len(list(ddl_only(dialect)))
    finally:
        if own:
            conn.close()


def _wrap(text: str, width: int) -> list[str]:
    words, lines, current = text.split(), [], ""
    for word in words:
        if current and len(current) + 1 + len(word) > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines


if __name__ == "__main__":
    import sys

    d = sys.argv[1] if len(sys.argv) > 1 else "postgres"
    print(render_schema_script(d), end="")
