"""JWT auth: register, login, current user."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app import db, security
from app.deps import get_current_user
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest) -> dict:
    exists = db.query_one("SELECT id FROM users WHERE email = ?", (body.email,))
    if exists:
        raise HTTPException(status_code=409, detail="Email already registered")
    user_id = db.insert_returning_id(
        "INSERT INTO users (email, password_hash, full_name) VALUES (?, ?, ?) RETURNING id",
        (body.email, security.hash_password(body.password), body.full_name),
    )
    return db.query_one("SELECT id, email, full_name, created_at FROM users WHERE id = ?", (user_id,))


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest) -> dict:
    user = db.query_one(
        "SELECT id, password_hash FROM users WHERE email = ?", (body.email,)
    )
    if user is None or not security.verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"access_token": security.create_access_token(user["id"]), "token_type": "bearer"}


@router.get("/me", response_model=UserOut)
def me(user: dict = Depends(get_current_user)) -> dict:
    return user
