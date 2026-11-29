from __future__ import annotations

from fastapi.testclient import TestClient


def test_product_crud_and_duplicate_sku(
    client: TestClient, auth_headers: dict, make_product: dict
) -> None:
    product = make_product(name="Widget", price=19.99)
    assert product["price"] == 19.99

    dup = client.post(
        "/api/v1/products",
        json={"sku": product["sku"], "name": "Other", "price": 1.0},
        headers=auth_headers,
    )
    assert dup.status_code == 409

    updated = client.put(
        f"/api/v1/products/{product['id']}",
        json={"price": 24.99},
        headers=auth_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["price"] == 24.99

    got = client.get(f"/api/v1/products/{product['id']}", headers=auth_headers)
    assert got.status_code == 200
    assert got.json()["sku"] == product["sku"]


def test_product_search_and_pagination(
    client: TestClient, auth_headers: dict, make_product: dict
) -> None:
    make_product(name="Alpha Gadget", sku="ALPHA-1")
    make_product(name="Beta Gadget", sku="BETA-1")
    make_product(name="Gamma Tool", sku="GAMMA-1")

    resp = client.get("/api/v1/products", params={"q": "gadget"}, headers=auth_headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 2

    by_sku = client.get("/api/v1/products", params={"q": "gamma"}, headers=auth_headers)
    assert [p["sku"] for p in by_sku.json()] == ["GAMMA-1"]

    page = client.get("/api/v1/products", params={"limit": 2, "skip": 0}, headers=auth_headers)
    assert len(page.json()) == 2


def test_product_delete_guarded_by_order_history(
    client: TestClient, auth_headers: dict, make_customer: dict, make_product: dict, make_stock
) -> None:
    customer = make_customer()
    product = make_product(price=2.0)
    make_stock(product["id"], 5)

    assert client.delete(f"/api/v1/products/{product['id']}", headers=auth_headers).status_code == 204

    product2 = make_product(price=3.0)
    make_stock(product2["id"], 5)
    order = client.post(
        "/api/v1/orders",
        json={"customer_id": customer["id"], "items": [{"product_id": product2["id"], "quantity": 1}]},
        headers=auth_headers,
    )
    assert order.status_code == 201
    resp = client.delete(f"/api/v1/products/{product2['id']}", headers=auth_headers)
    assert resp.status_code == 409


def test_product_404(client: TestClient, auth_headers: dict) -> None:
    assert client.get("/api/v1/products/999", headers=auth_headers).status_code == 404
    assert client.put("/api/v1/products/999", json={"name": "x"}, headers=auth_headers).status_code == 404
