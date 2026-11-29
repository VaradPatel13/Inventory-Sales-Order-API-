# Inventory & Sales Order API

FastAPI + PostgreSQL API for **customers, products, stock and orders** — handwritten SQL,
transactional stock updates with rollback, JWT auth, an indexed schema with documented
rationale, SQL reporting endpoints, automated tests and Docker.

## Highlights

- **Handwritten SQL everywhere** — no ORM. One thin layer (`app/db.py`) handles both
  PostgreSQL (production) and SQLite (tests / zero-dependency dev) with `?` placeholders.
- **Atomic order placement** — `BEGIN → SELECT … FOR UPDATE → validate → INSERT order +
  items → UPDATE stock → COMMIT`. Any failure (unknown product, insufficient stock,
  duplicate lines) triggers **ROLLBACK**: nothing is ever partially applied.
- **Indexed schema with documented rationale** — see [`sql/schema.sql`](sql/schema.sql)
  (inline comments) and [`docs/SCHEMA_RATIONALE.md`](docs/SCHEMA_RATIONALE.md).
  A parity test fails if the file drifts from the generator.
- **JWT auth** — bcrypt password hashing, `POST /auth/register`, `POST /auth/login`,
  bearer-protected routes (`PyJWT`, HS256).
- **SQL reporting** — joins + `GROUP BY` aggregations computed in the database:
  sales-by-product, revenue-by-customer, daily-sales, low-stock.
- **36 pytest tests** — happy paths *and* adversarial cases, including a multi-item
  order proving full rollback leaves stock untouched.

## Stack

| Layer | Choice |
|---|---|
| API | FastAPI + Uvicorn |
| Validation | Pydantic v2 |
| Database | PostgreSQL 16 (prod) / SQLite (dev & tests) |
| SQL | Handwritten, parameterized everywhere |
| Auth | JWT (PyJWT HS256) + bcrypt |
| Tests | pytest + httpx TestClient |
| Container | Docker + Compose |

## Quick start

### Option A — Docker (PostgreSQL)

```bash
docker compose up --build
# API:      http://localhost:8000/docs
# Health:   http://localhost:8000/health
```

### Option B — Local (SQLite, zero setup)

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload          # http://localhost:8000/docs
```

### Run tests

```bash
pytest app/tests -v
```

## API

| Method | Path | Description |
|---|---|---|
| POST | `/auth/register` | Create account → `201` (`409` duplicate email) |
| POST | `/auth/login` | Get JWT → `200` (`401` bad credentials) |
| GET | `/auth/me` | Current user |
| POST/GET | `/api/v1/customers` | Create / list (`?q=` search) |
| GET/PUT/DELETE | `/api/v1/customers/{id}` | Read / update / delete (`409` if orders exist) |
| POST/GET | `/api/v1/products` | Create (`409` duplicate SKU) / list (`?q=` name\|sku) |
| GET/PUT/DELETE | `/api/v1/products/{id}` | Read / update / delete (`409` if ordered) |
| POST/GET | `/api/v1/stock` | Create stock row (`409` duplicate) / list all |
| GET | `/api/v1/stock/low-stock` | Stock at/below threshold, biggest shortage first |
| GET/PUT | `/api/v1/stock/{product_id}` | Read / update quantity & threshold |
| POST | `/api/v1/stock/{product_id}/adjust` | Atomic delta (`409` if it would go negative) |
| POST | `/api/v1/orders` | **Place order — atomic stock deduction** (`409` insufficient) |
| GET | `/api/v1/orders` | List (`?customer_id=`, `?status=`, pagination) |
| GET | `/api/v1/orders/{id}` | Order with line items |
| PATCH | `/api/v1/orders/{id}/cancel` | Cancel + restore stock (`400` double-cancel) |
| GET | `/api/v1/reports/sales-by-product` | Units + revenue per product (LEFT JOIN + SUM) |
| GET | `/api/v1/reports/revenue-by-customer` | Orders count + spend per customer |
| GET | `/api/v1/reports/daily-sales` | Orders + revenue grouped by day |
| GET | `/api/v1/reports/low-stock` | Shortage report (JOIN + computed column) |
| GET | `/health` | Liveness + active SQL dialect |

All routes except `/auth/*`, `/`, `/health` require `Authorization: Bearer <token>`.

## Example session

```bash
# 1. Register + login
curl -X POST localhost:8000/auth/register -H "Content-Type: application/json" \
  -d '{"email":"me@shop.dev","password":"secret123","full_name":"Me"}'
TOKEN=$(curl -X POST localhost:8000/auth/login -H "Content-Type: application/json" \
  -d '{"email":"me@shop.dev","password":"secret123"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
AUTH="Authorization: Bearer $TOKEN"

# 2. Customer + product + stock
curl -X POST localhost:8000/api/v1/customers -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"name":"Acme","email":"acme@corp.dev"}'
curl -X POST localhost:8000/api/v1/products -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"sku":"WID-1","name":"Widget","price":9.99}'
curl -X POST localhost:8000/api/v1/stock -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"product_id":1,"quantity":100,"low_stock_threshold":10}'

# 3. Order (deducts stock atomically; 409 + rollback if insufficient)
curl -X POST localhost:8000/api/v1/orders -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"customer_id":1,"items":[{"product_id":1,"quantity":3}]}'

# 4. Reports
curl localhost:8000/api/v1/reports/sales-by-product -H "$AUTH"
```

## Project structure

```
.
├── app/
│   ├── main.py            # FastAPI app, CORS, lifespan (schema ensure)
│   ├── config.py          # env-driven settings
│   ├── db.py              # handwritten-SQL layer: txn/rollback, dialect helpers
│   ├── schema.py          # single source of truth for DDL + index rationale
│   ├── security.py        # bcrypt + JWT
│   ├── deps.py            # bearer auth dependency
│   ├── schemas.py         # Pydantic v2 models
│   ├── init_db.py         # python -m app.init_db (Docker entrypoint)
│   ├── routers/           # auth, customers, products, stock, orders, reports
│   └── tests/             # 36 pytest tests
├── sql/schema.sql         # canonical Postgres DDL (generated, parity-tested)
├── docs/SCHEMA_RATIONALE.md
├── Dockerfile
├── docker-compose.yml     # postgres:16 + api
└── requirements.txt
```

## Design decisions

- **`FOR UPDATE` on Postgres, plain reads on SQLite** — row locks stop two concurrent
  orders from overselling the same stock row; SQLite serializes writers natively.
- **Snapshot pricing** — `orders.total_amount` and `order_items.unit_price` are captured
  at placement, so price changes never rewrite history.
- **`CHECK` constraints** as the last line of defense: `quantity >= 0`, `price >= 0`,
  valid status enum — the database rejects bad state even if app logic has a bug.
- **`ON DELETE RESTRICT`** for order history (can't delete a customer/product that has
  orders — API returns `409` with a clear message).

## License

MIT
