"""Stock endpoints — 1:1 with products, guarded adjustments, low-stock view."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app import db
from app.deps import get_current_user
from app.schemas import StockAdjust, StockCreate, StockOut, StockUpdate

router = APIRouter(
    prefix="/api/v1/stock",
    tags=["stock"],
    dependencies=[Depends(get_current_user)],
)

_SELECT = (
    "SELECT s.product_id, p.sku AS product_sku, p.name AS product_name, "
    "s.quantity, s.low_stock_threshold, s.updated_at "
    "FROM stock s JOIN products p ON p.id = s.product_id"
)


def _decorate(row: dict) -> dict:
    row["is_low_stock"] = row["quantity"] <= row["low_stock_threshold"]
    return row


def _get_or_404(product_id: int) -> dict:
    row = db.query_one(f"{_SELECT} WHERE s.product_id = ?", (product_id,))
    if row is None:
        raise HTTPException(status_code=404, detail="Stock record not found")
    return _decorate(row)


@router.post("", response_model=StockOut, status_code=status.HTTP_201_CREATED)
def create_stock(body: StockCreate) -> dict:
    if db.query_one("SELECT id FROM products WHERE id = ?", (body.product_id,)) is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if db.query_one(
        "SELECT product_id FROM stock WHERE product_id = ?", (body.product_id,)
    ):
        raise HTTPException(status_code=409, detail="Stock record already exists for product")
    db.execute(
        "INSERT INTO stock (product_id, quantity, low_stock_threshold) VALUES (?, ?, ?)",
        (body.product_id, body.quantity, body.low_stock_threshold),
    )
    return _get_or_404(body.product_id)


@router.get("", response_model=list[StockOut])
def list_stock() -> list[dict]:
    return [_decorate(r) for r in db.query(f"{_SELECT} ORDER BY p.sku")]


@router.get("/low-stock", response_model=list[dict])
def low_stock() -> list[dict]:
    """Every stock row at/below its threshold, biggest shortage first (SQL join)."""
    rows = db.query(
        "SELECT s.product_id, p.sku AS product_sku, p.name AS product_name, "
        "s.quantity, s.low_stock_threshold, "
        "(s.low_stock_threshold - s.quantity) AS shortage, s.updated_at "
        "FROM stock s JOIN products p ON p.id = s.product_id "
        "WHERE s.quantity <= s.low_stock_threshold "
        "ORDER BY shortage DESC, p.sku"
    )
    return [_decorate(r) for r in rows]


@router.get("/{product_id}", response_model=StockOut)
def get_stock(product_id: int) -> dict:
    return _get_or_404(product_id)


@router.put("/{product_id}", response_model=StockOut)
def update_stock(product_id: int, body: StockUpdate) -> dict:
    _get_or_404(product_id)
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return _get_or_404(product_id)
    set_clause = ", ".join(f"{col} = ?" for col in fields)
    db.execute(
        f"UPDATE stock SET {set_clause}, updated_at = CURRENT_TIMESTAMP "
        "WHERE product_id = ?",
        (*fields.values(), product_id),
    )
    return _get_or_404(product_id)


@router.post("/{product_id}/adjust", response_model=StockOut)
def adjust_stock(product_id: int, body: StockAdjust) -> dict:
    """Atomic +/- adjustment; rejects writes that would drive quantity negative."""
    _get_or_404(product_id)
    if body.delta == 0:
        return _get_or_404(product_id)
    with db.transaction() as conn:
        current = db.query_one(
            "SELECT quantity FROM stock WHERE product_id = ?"
            f"{db.for_update()}",
            (product_id,),
            conn,
        )
        new_quantity = current["quantity"] + body.delta
        if new_quantity < 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Insufficient stock: only {current['quantity']} on hand",
            )
        db.execute(
            "UPDATE stock SET quantity = ?, updated_at = CURRENT_TIMESTAMP "
            "WHERE product_id = ?",
            (new_quantity, product_id),
            conn,
        )
    return _get_or_404(product_id)
