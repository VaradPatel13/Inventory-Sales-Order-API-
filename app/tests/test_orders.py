"""Order placement: atomicity, rollback, and stock restoration."""
from __future__ import annotations

from fastapi.testclient import TestClient


def _stock_quantity(client: TestClient, headers: dict, product_id: int) -> int:
    resp = client.get(f"/api/v1/stock/{product_id}", headers=headers)
    assert resp.status_code == 200
    return resp.json()["quantity"]


def test_order_success_deducts_stock_and_totals(
    client: TestClient,
    auth_headers: dict,
    make_customer: dict,
    make_product: dict,
    make_stock,
) -> None:
    customer = make_customer()
    p1 = make_product(price=10.0)
    p2 = make_product(price=5.5)
    make_stock(p1["id"], 10)
    make_stock(p2["id"], 10)

    resp = client.post(
        "/api/v1/orders",
        json={
            "customer_id": customer["id"],
            "items": [
                {"product_id": p1["id"], "quantity": 3},
                {"product_id": p2["id"], "quantity": 2},
            ],
        },
        headers=auth_headers,
    )
    assert resp.status_code == 201, resp.text
    order = resp.json()
    assert order["status"] == "confirmed"
    assert order["total_amount"] == 41.0
    assert len(order["items"]) == 2
    assert order["items"][0]["line_total"] == 30.0

    assert _stock_quantity(client, auth_headers, p1["id"]) == 7
    assert _stock_quantity(client, auth_headers, p2["id"]) == 8


def test_insufficient_stock_rejected_and_stock_unchanged(
    client: TestClient,
    auth_headers: dict,
    make_customer: dict,
    make_product: dict,
    make_stock,
) -> None:
    customer = make_customer()
    product = make_product(price=10.0)
    make_stock(product["id"], 5)

    resp = client.post(
        "/api/v1/orders",
        json={"customer_id": customer["id"], "items": [{"product_id": product["id"], "quantity": 6}]},
        headers=auth_headers,
    )
    assert resp.status_code == 409
    assert "Insufficient stock" in resp.json()["detail"]
    assert _stock_quantity(client, auth_headers, product["id"]) == 5

    orders = client.get("/api/v1/orders", headers=auth_headers)
    assert orders.json() == []


def test_multi_item_rollback_leaves_all_stock_untouched(
    client: TestClient,
    auth_headers: dict,
    make_customer: dict,
    make_product: dict,
    make_stock,
) -> None:
    """First item is available, second is not -> the WHOLE order must roll back."""
    customer = make_customer()
    ok_product = make_product(price=10.0)
    bad_product = make_product(price=20.0)
    make_stock(ok_product["id"], 100)
    make_stock(bad_product["id"], 1)

    resp = client.post(
        "/api/v1/orders",
        json={
            "customer_id": customer["id"],
            "items": [
                {"product_id": ok_product["id"], "quantity": 5},
                {"product_id": bad_product["id"], "quantity": 50},
            ],
        },
        headers=auth_headers,
    )
    assert resp.status_code == 409

    # Rollback proof: the first item's stock was NOT deducted either.
    assert _stock_quantity(client, auth_headers, ok_product["id"]) == 100
    assert _stock_quantity(client, auth_headers, bad_product["id"]) == 1
    assert client.get("/api/v1/orders", headers=auth_headers).json() == []


def test_duplicate_items_in_order_400(
    client: TestClient, auth_headers: dict, make_customer: dict, make_product: dict
) -> None:
    customer = make_customer()
    product = make_product()
    resp = client.post(
        "/api/v1/orders",
        json={
            "customer_id": customer["id"],
            "items": [
                {"product_id": product["id"], "quantity": 1},
                {"product_id": product["id"], "quantity": 2},
            ],
        },
        headers=auth_headers,
    )
    assert resp.status_code == 400


def test_unknown_customer_404(
    client: TestClient, auth_headers: dict, make_product: dict
) -> None:
    product = make_product()
    resp = client.post(
        "/api/v1/orders",
        json={"customer_id": 999, "items": [{"product_id": product["id"], "quantity": 1}]},
        headers=auth_headers,
    )
    assert resp.status_code == 404


def test_unknown_product_404(
    client: TestClient, auth_headers: dict, make_customer: dict
) -> None:
    customer = make_customer()
    resp = client.post(
        "/api/v1/orders",
        json={"customer_id": customer["id"], "items": [{"product_id": 999, "quantity": 1}]},
        headers=auth_headers,
    )
    assert resp.status_code == 404


def test_missing_stock_record_409(
    client: TestClient, auth_headers: dict, make_customer: dict, make_product: dict
) -> None:
    customer = make_customer()
    product = make_product()
    resp = client.post(
        "/api/v1/orders",
        json={"customer_id": customer["id"], "items": [{"product_id": product["id"], "quantity": 1}]},
        headers=auth_headers,
    )
    assert resp.status_code == 409
    assert "No stock record" in resp.json()["detail"]


def test_cancel_restores_stock_and_blocks_double_cancel(
    client: TestClient,
    auth_headers: dict,
    make_customer: dict,
    make_product: dict,
    make_stock,
) -> None:
    customer = make_customer()
    product = make_product(price=7.0)
    make_stock(product["id"], 20)

    order = client.post(
        "/api/v1/orders",
        json={"customer_id": customer["id"], "items": [{"product_id": product["id"], "quantity": 4}]},
        headers=auth_headers,
    ).json()
    assert _stock_quantity(client, auth_headers, product["id"]) == 16

    cancelled = client.patch(f"/api/v1/orders/{order['id']}/cancel", headers=auth_headers)
    assert cancelled.status_code == 200
    body = cancelled.json()
    assert body["status"] == "cancelled"
    assert body["cancelled_at"] is not None
    assert _stock_quantity(client, auth_headers, product["id"]) == 20

    again = client.patch(f"/api/v1/orders/{order['id']}/cancel", headers=auth_headers)
    assert again.status_code == 400
    assert _stock_quantity(client, auth_headers, product["id"]) == 20


def test_order_list_filters_and_404(
    client: TestClient,
    auth_headers: dict,
    make_customer: dict,
    make_product: dict,
    make_stock,
) -> None:
    customer = make_customer()
    product = make_product(price=2.0)
    make_stock(product["id"], 10)
    created = client.post(
        "/api/v1/orders",
        json={"customer_id": customer["id"], "items": [{"product_id": product["id"], "quantity": 2}]},
        headers=auth_headers,
    ).json()

    listed = client.get("/api/v1/orders", headers=auth_headers)
    assert len(listed.json()) == 1
    assert listed.json()[0]["items_count"] == 1

    filtered = client.get(
        "/api/v1/orders", params={"customer_id": customer["id"]}, headers=auth_headers
    )
    assert len(filtered.json()) == 1

    by_status = client.get("/api/v1/orders", params={"status": "cancelled"}, headers=auth_headers)
    assert by_status.json() == []

    got = client.get(f"/api/v1/orders/{created['id']}", headers=auth_headers)
    assert got.status_code == 200
    assert got.json()["items"][0]["unit_price"] == 2.0

    assert client.get("/api/v1/orders/999", headers=auth_headers).status_code == 404
    assert client.patch("/api/v1/orders/999/cancel", headers=auth_headers).status_code == 404
