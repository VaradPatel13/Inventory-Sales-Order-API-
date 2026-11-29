"""Reporting endpoints: joins + aggregations verified end to end."""
from __future__ import annotations

from fastapi.testclient import TestClient


def _seed(client: TestClient, headers: dict, make_customer, make_product, make_stock):
    alice = make_customer(name="Alice", email="alice@shop.dev")
    bob = make_customer(name="Bob", email="bob@shop.dev")
    pen = make_product(name="Pen", sku="PEN-1", price=2.0)
    desk = make_product(name="Desk", sku="DESK-1", price=100.0)
    make_stock(pen["id"], 50, threshold=5)
    make_stock(desk["id"], 50, threshold=5)

    client.post(
        "/api/v1/orders",
        json={"customer_id": alice["id"], "items": [{"product_id": pen["id"], "quantity": 10}]},
        headers=headers,
    )
    client.post(
        "/api/v1/orders",
        json={
            "customer_id": bob["id"],
            "items": [
                {"product_id": pen["id"], "quantity": 5},
                {"product_id": desk["id"], "quantity": 1},
            ],
        },
        headers=headers,
    )
    return alice, bob, pen, desk


def test_sales_by_product(
    client: TestClient, auth_headers: dict, make_customer, make_product, make_stock
) -> None:
    _seed(client, auth_headers, make_customer, make_product, make_stock)

    resp = client.get("/api/v1/reports/sales-by-product", headers=auth_headers)
    assert resp.status_code == 200
    rows = {r["sku"]: r for r in resp.json()}
    assert rows["PEN-1"]["units_sold"] == 15
    assert rows["PEN-1"]["revenue"] == 30.0
    assert rows["DESK-1"]["units_sold"] == 1
    assert rows["DESK-1"]["revenue"] == 100.0
    # Desk (higher revenue) sorts first.
    assert [r["sku"] for r in resp.json()][0] == "DESK-1"


def test_revenue_by_customer(
    client: TestClient, auth_headers: dict, make_customer, make_product, make_stock
) -> None:
    _seed(client, auth_headers, make_customer, make_product, make_stock)

    resp = client.get("/api/v1/reports/revenue-by-customer", headers=auth_headers)
    assert resp.status_code == 200
    rows = {r["customer_name"]: r for r in resp.json()}
    assert rows["Alice"]["orders_count"] == 1
    assert rows["Alice"]["total_spent"] == 20.0
    assert rows["Bob"]["total_spent"] == 110.0  # 5 pens + 1 desk
    assert rows["Bob"]["orders_count"] == 1


def test_daily_sales(
    client: TestClient, auth_headers: dict, make_customer, make_product, make_stock
) -> None:
    _seed(client, auth_headers, make_customer, make_product, make_stock)

    resp = client.get("/api/v1/reports/daily-sales", headers=auth_headers)
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["orders_count"] == 2
    assert rows[0]["revenue"] == 130.0


def test_sales_by_product_excludes_cancelled_orders(
    client: TestClient, auth_headers: dict, make_customer, make_product, make_stock
) -> None:
    alice, _bob, _pen, _desk = _seed(
        client, auth_headers, make_customer, make_product, make_stock
    )
    alice_orders = client.get(
        "/api/v1/orders", params={"customer_id": alice["id"]}, headers=auth_headers
    ).json()
    assert client.patch(
        f"/api/v1/orders/{alice_orders[0]['id']}/cancel", headers=auth_headers
    ).status_code == 200

    resp = client.get("/api/v1/reports/sales-by-product", headers=auth_headers)
    rows = {r["sku"]: r for r in resp.json()}
    assert rows["DESK-1"]["revenue"] == 100.0  # the cancelled Alice order was pens only
    daily = client.get("/api/v1/reports/daily-sales", headers=auth_headers).json()
    assert daily[0]["revenue"] == 110.0


def test_low_stock_report(
    client: TestClient, auth_headers: dict, make_customer, make_product, make_stock
) -> None:
    _seed(client, auth_headers, make_customer, make_product, make_stock)
    low = make_product(name="Tape", sku="TAPE-1", price=1.0)
    make_stock(low["id"], 2, threshold=10)

    resp = client.get("/api/v1/reports/low-stock", headers=auth_headers)
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["sku"] == "TAPE-1"
    assert rows[0]["shortage"] == 8
