# Schema Rationale — Indexes & Constraints

Canonical DDL: [`sql/schema.sql`](../sql/schema.sql) (generated from `app/schema.py`,
parity enforced by `tests/test_schema_parity.py`).

## Tables

| Table | Purpose | Key constraints |
|---|---|---|
| `users` | JWT login accounts (kept separate from CRM customers) | unique `email` |
| `customers` | CRM entities referenced by orders | unique `email` |
| `products` | Catalog | unique `sku`, `price >= 0` |
| `stock` | One row per product (PK = `product_id`, 1:1 join) | `quantity >= 0`, `low_stock_threshold >= 0` |
| `orders` | Order header; `total_amount` is a snapshot at placement | `status IN ('confirmed','cancelled')`, `total_amount >= 0` |
| `order_items` | Line items; `unit_price` snapshots purchase-time price | `quantity > 0`, `UNIQUE(order_id, product_id)` |

## Index decisions

| Index | Rationale |
|---|---|
| `idx_users_email` (UNIQUE) | `/auth/login` looks up by email on every request — unique b-tree gives O(log n) lookups **and** rejects duplicate accounts race-proof at the DB level. |
| `idx_customers_email` (UNIQUE) | Prevents duplicate customer records; speeds email filters. |
| `idx_customers_name` | Customer list search/sort by name. |
| `idx_products_sku` (UNIQUE) | SKU is the business key. Application-level checks race; the unique index is the real guarantee. Also turns product-by-SKU lookups into index seeks. |
| `idx_products_name` | Catalog text search / sort by name. |
| `idx_orders_customer_created` | Composite `(customer_id, created_at)` matches the two hottest access paths: per-customer order history (`WHERE customer_id = ? ORDER BY created_at`) and the revenue-by-customer aggregation grouping. A single-column index would force a filter + sort. |
| `idx_orders_created_at` | Daily-sales report filters/groups by date range — without it the aggregate full-scans `orders`. |
| `idx_order_items_order_id` | Order-detail join (`order_items WHERE order_id = ?`) otherwise scans the whole line-item table. |
| `idx_order_items_product_id` | Sales-by-product aggregation joins `order_items → products` on `product_id`; index probes replace a hash build over every line item. |

## Why not more indexes?

`stock` is 1:1 with `products` (PK join), so its PK **is** the index. Every extra index
slows writes, and orders/stock tables are write-heavy (each order writes 1 header +
N items + N stock updates). Indexes were added only where a concrete query pattern
(JWT login, SKU lookup, report joins) reads the table.

## Data-integrity decisions

- **`NUMERIC(10,2)` for all money** — never float; totals and report sums don't drift.
- **Snapshot pricing** — `orders.total_amount` and `order_items.unit_price` are written
  at placement time, so later price edits never rewrite history.
- **`CHECK (quantity >= 0)`** — the DB itself rejects a negative stock level, even if
  application logic has a bug.
- **`ON DELETE RESTRICT`** on `orders → customers` and `order_items → products` —
  history cannot be orphaned by a cascade; the API returns `409` instead.
- **Atomic order placement** — `BEGIN → SELECT … FOR UPDATE → validate → INSERT →
  UPDATE stock → COMMIT`, with automatic `ROLLBACK` on any failure, so stock and order
  records can never fall out of sync.
