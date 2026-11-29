"""Test bootstrap: SQLite DATABASE_URL is set BEFORE the app is imported."""
from __future__ import annotations

import os
import pathlib

os.environ["DATABASE_URL"] = "sqlite:///./test_inventory.db"
os.environ["JWT_SECRET"] = "test-secret-0123456789abcdef0123456789abcdef"
os.environ["AUTO_CREATE_SCHEMA"] = "false"

import pytest
from fastapi.testclient import TestClient

from app import db, schema
from app.main import app

TABLES = ["order_items", "orders", "stock", "products", "customers", "users"]
DB_FILE = pathlib.Path(__file__).resolve().parents[2] / "test_inventory.db"


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    if DB_FILE.exists():
        DB_FILE.unlink()
    schema.create_schema("sqlite")


@pytest.fixture(autouse=True)
def _clean_tables() -> None:
    for table in TABLES:
        db.execute(f"DELETE FROM {table}")
    db.execute("DELETE FROM sqlite_sequence WHERE name IN (%s)" % ",".join("?" for _ in TABLES), TABLES)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def auth_headers(client: TestClient) -> dict[str, str]:
    email = f"user{os.urandom(4).hex()}@test.dev"
    client.post("/auth/register", json={"email": email, "password": "secret123", "full_name": "Tester"})
    resp = client.post("/auth/login", json={"email": email, "password": "secret123"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def make_customer(client: TestClient, auth_headers: dict):
    counter = {"n": 0}

    def _make(name: str | None = None, email: str | None = None) -> dict:
        counter["n"] += 1
        payload = {
            "name": name or f"Customer {counter['n']}",
            "email": email if email is not None else f"cust{counter['n']}@shop.dev",
            "phone": "555-0100",
        }
        resp = client.post("/api/v1/customers", json=payload, headers=auth_headers)
        assert resp.status_code == 201, resp.text
        return resp.json()

    return _make


@pytest.fixture
def make_product(client: TestClient, auth_headers: dict):
    counter = {"n": 0}

    def _make(name: str | None = None, price: float = 10.0, sku: str | None = None) -> dict:
        counter["n"] += 1
        payload = {
            "sku": sku or f"SKU-{counter['n']:03d}",
            "name": name or f"Product {counter['n']}",
            "price": price,
            "description": "test product",
        }
        resp = client.post("/api/v1/products", json=payload, headers=auth_headers)
        assert resp.status_code == 201, resp.text
        return resp.json()

    return _make


@pytest.fixture
def make_stock(client: TestClient, auth_headers: dict):
    def _stock(product_id: int, quantity: int, threshold: int = 10) -> dict:
        resp = client.post(
            "/api/v1/stock",
            json={"product_id": product_id, "quantity": quantity, "low_stock_threshold": threshold},
            headers=auth_headers,
        )
        assert resp.status_code == 201, resp.text
        return resp.json()

    return _stock
