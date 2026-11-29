from __future__ import annotations

from fastapi.testclient import TestClient


def test_stock_create_list_get(
    client: TestClient, auth_headers: dict, make_product: dict, make_stock
) -> None:
    product = make_product()
    created = make_stock(product["id"], 50, threshold=10)
    assert created["quantity"] == 50
    assert created["is_low_stock"] is False

    assert client.get(f"/api/v1/stock/{product['id']}", headers=auth_headers).status_code == 200

    listed = client.get("/api/v1/stock", headers=auth_headers)
    assert len(listed.json()) == 1
    assert listed.json()[0]["product_sku"] == product["sku"]


def test_stock_duplicate_409_and_missing_product_404(
    client: TestClient, auth_headers: dict, make_product: dict, make_stock
) -> None:
    product = make_product()
    make_stock(product["id"], 5)

    dup = client.post(
        "/api/v1/stock",
        json={"product_id": product["id"], "quantity": 1},
        headers=auth_headers,
    )
    assert dup.status_code == 409

    missing = client.post(
        "/api/v1/stock",
        json={"product_id": 999, "quantity": 1},
        headers=auth_headers,
    )
    assert missing.status_code == 404


def test_negative_quantity_rejected_422(
    client: TestClient, auth_headers: dict, make_product: dict
) -> None:
    product = make_product()
    resp = client.post(
        "/api/v1/stock",
        json={"product_id": product["id"], "quantity": -1},
        headers=auth_headers,
    )
    assert resp.status_code == 422


def test_low_stock_sorted_by_shortage(
    client: TestClient, auth_headers: dict, make_product: dict, make_stock
) -> None:
    p1 = make_product(sku="LOW-1")
    p2 = make_product(sku="LOW-2")
    p3 = make_product(sku="OK-1")
    make_stock(p1["id"], 9, threshold=10)   # shortage 1
    make_stock(p2["id"], 0, threshold=15)  # shortage 15 (first)
    make_stock(p3["id"], 100, threshold=10)

    resp = client.get("/api/v1/stock/low-stock", headers=auth_headers)
    assert resp.status_code == 200
    rows = resp.json()
    assert [r["product_sku"] for r in rows] == ["LOW-2", "LOW-1"]
    assert rows[0]["shortage"] == 15
    assert rows[0]["is_low_stock"] is True


def test_adjust_stock_rejects_negative_result(
    client: TestClient, auth_headers: dict, make_product: dict, make_stock
) -> None:
    product = make_product()
    make_stock(product["id"], 10)

    ok = client.post(
        f"/api/v1/stock/{product['id']}/adjust",
        json={"delta": -4},
        headers=auth_headers,
    )
    assert ok.status_code == 200
    assert ok.json()["quantity"] == 6

    blocked = client.post(
        f"/api/v1/stock/{product['id']}/adjust",
        json={"delta": -100},
        headers=auth_headers,
    )
    assert blocked.status_code == 409

    unchanged = client.get(f"/api/v1/stock/{product['id']}", headers=auth_headers)
    assert unchanged.json()["quantity"] == 6
