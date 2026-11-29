-- Inventory & Sales Order API — canonical schema
-- Dialect: PostgreSQL
-- Generated from app/schema.py (parity enforced by tests/test_schema_parity.py)
-- Regenerate: python -m app.schema > sql/schema.sql


-- Login accounts for JWT auth, stored separately from CRM customers.
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(120) NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- CRM entity referenced by orders.
CREATE TABLE IF NOT EXISTS customers (
    id SERIAL PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    email VARCHAR(255),
    phone VARCHAR(40),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Catalog. Money is NUMERIC(10,2), never float, so totals never drift.
CREATE TABLE IF NOT EXISTS products (
    id SERIAL PRIMARY KEY,
    sku VARCHAR(64) NOT NULL,
    name VARCHAR(200) NOT NULL,
    price NUMERIC(10, 2) NOT NULL CHECK (price >= 0),
    description TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- One stock row per product (PK = product_id) — 1:1 join is an index seek, and CHECK
-- guarantees quantity can never go negative at rest.
CREATE TABLE IF NOT EXISTS stock (
    product_id INTEGER NOT NULL PRIMARY KEY
        REFERENCES products(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    low_stock_threshold INTEGER NOT NULL DEFAULT 10 CHECK (low_stock_threshold >= 0),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Order header. total_amount is a snapshot at placement time so later price changes never
-- rewrite history.
CREATE TABLE IF NOT EXISTS orders (
    id SERIAL PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
    status VARCHAR(16) NOT NULL DEFAULT 'confirmed'
        CHECK (status IN ('confirmed', 'cancelled')),
    total_amount NUMERIC(10, 2) NOT NULL CHECK (total_amount >= 0),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cancelled_at TIMESTAMP
);

-- Line items. unit_price snapshots the price at purchase; UNIQUE(order_id, product_id) blocks
-- duplicate lines per order.
CREATE TABLE IF NOT EXISTS order_items (
    id SERIAL PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(10, 2) NOT NULL CHECK (unit_price >= 0),
    UNIQUE (order_id, product_id)
);

-- Login looks up by email on every /auth/login — unique index makes the lookup O(log n) and
-- rejects duplicate accounts at the DB level.
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users (email);

-- Prevents duplicate customer records; speeds email lookups/filters.
CREATE UNIQUE INDEX IF NOT EXISTS idx_customers_email ON customers (email);

-- Customer list search filters/sorts by name.
CREATE INDEX IF NOT EXISTS idx_customers_name ON customers (name);

-- SKU is the business key: uniqueness enforced by the DB (race-proof), and product-by-SKU
-- lookups become index seeks.
CREATE UNIQUE INDEX IF NOT EXISTS idx_products_sku ON products (sku);

-- Catalog search/sort by name (prefix scans).
CREATE INDEX IF NOT EXISTS idx_products_name ON products (name);

-- Composite index matches the two hottest order queries: per-customer history (`WHERE
-- customer_id = ?` + time order) and the revenue-by-customer report grouping.
CREATE INDEX IF NOT EXISTS idx_orders_customer_created ON orders (customer_id, created_at);

-- Daily-sales report groups/filters by date range — without this the aggregate full-scans
-- orders.
CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders (created_at);

-- Order detail join: fetch line items for one order without scanning.
CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items (order_id);

-- Sales-by-product aggregation joins order_items to products on product_id — index-only probes
-- instead of a hash of the whole table.
CREATE INDEX IF NOT EXISTS idx_order_items_product_id ON order_items (product_id);
