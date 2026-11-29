from __future__ import annotations

from fastapi.testclient import TestClient


def test_register_and_me(client: TestClient) -> None:
    resp = client.post(
        "/auth/register",
        json={"email": "a@b.com", "password": "password1", "full_name": "Alice"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "a@b.com"
    assert "password" not in body and "password_hash" not in body

    login = client.post("/auth/login", json={"email": "a@b.com", "password": "password1"})
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "a@b.com"


def test_register_duplicate_email_409(client: TestClient) -> None:
    payload = {"email": "dup@b.com", "password": "password1", "full_name": "A"}
    assert client.post("/auth/register", json=payload).status_code == 201
    assert client.post("/auth/register", json=payload).status_code == 409


def test_register_weak_password_422(client: TestClient) -> None:
    resp = client.post(
        "/auth/register",
        json={"email": "w@b.com", "password": "short", "full_name": "W"},
    )
    assert resp.status_code == 422


def test_login_wrong_password_401(client: TestClient) -> None:
    client.post(
        "/auth/register",
        json={"email": "c@d.com", "password": "password1", "full_name": "C"},
    )
    resp = client.post("/auth/login", json={"email": "c@d.com", "password": "wrongpass1"})
    assert resp.status_code == 401


def test_login_unknown_email_401(client: TestClient) -> None:
    resp = client.post("/auth/login", json={"email": "ghost@x.com", "password": "password1"})
    assert resp.status_code == 401


def test_protected_route_requires_token(client: TestClient) -> None:
    assert client.get("/api/v1/products").status_code == 401
    assert client.get("/api/v1/products", headers={"Authorization": "Bearer bad"}).status_code == 401
