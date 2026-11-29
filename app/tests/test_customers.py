from __future__ import annotations

from fastapi.testclient import TestClient


def test_customer_crud(client: TestClient, auth_headers: dict) -> None:
    create = client.post(
        "/api/v1/customers",
        json={"name": "Bob", "email": "bob@shop.dev", "phone": "123"},
        headers=auth_headers,
    )
    assert create.status_code == 201
    cid = create.json()["id"]

    got = client.get(f"/api/v1/customers/{cid}", headers=auth_headers)
    assert got.status_code == 200
    assert got.json()["name"] == "Bob"

    updated = client.put(
        f"/api/v1/customers/{cid}",
        json={"name": "Bobby"},
        headers=auth_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Bobby"

    listed = client.get("/api/v1/customers", headers=auth_headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    assert client.delete(f"/api/v1/customers/{cid}", headers=auth_headers).status_code == 204
    assert client.get(f"/api/v1/customers/{cid}", headers=auth_headers).status_code == 404


def test_duplicate_customer_email_409(client: TestClient, auth_headers: dict) -> None:
    payload = {"name": "X", "email": "x@shop.dev"}
    assert client.post("/api/v1/customers", json=payload, headers=auth_headers).status_code == 201
    assert client.post("/api/v1/customers", json=payload, headers=auth_headers).status_code == 409


def test_customer_search(client: TestClient, auth_headers: dict) -> None:
    client.post("/api/v1/customers", json={"name": "Alpha"}, headers=auth_headers)
    client.post("/api/v1/customers", json={"name": "Beta"}, headers=auth_headers)
    resp = client.get("/api/v1/customers", params={"q": "alp"}, headers=auth_headers)
    assert resp.status_code == 200
    assert [c["name"] for c in resp.json()] == ["Alpha"]


def test_customer_delete_blocked_by_orders(
    client: TestClient, auth_headers: dict, make_customer: dict, make_product: dict, make_stock
) -> None:
    customer = make_customer()
    product = make_product(price=5.0)
    make_stock(product["id"], 10)
    order = client.post(
        "/api/v1/orders",
        json={"customer_id": customer["id"], "items": [{"product_id": product["id"], "quantity": 1}]},
        headers=auth_headers,
    )
    assert order.status_code == 201

    resp = client.delete(f"/api/v1/customers/{customer['id']}", headers=auth_headers)
    assert resp.status_code == 409
    assert "orders" in resp.json()["detail"]


def test_customer_404(client: TestClient, auth_headers: dict) -> None:
    assert client.get("/api/v1/customers/999", headers=auth_headers).status_code == 404
    assert client.put("/api/v1/customers/999", json={"name": "n"}, headers=auth_headers).status_code == 404
    assert client.delete("/api/v1/customers/999", headers=auth_headers).status_code == 404
