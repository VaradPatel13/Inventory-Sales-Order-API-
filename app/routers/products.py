"""Product CRUD — SKU unique at DB level, delete guarded against order history."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app import db
from app.deps import get_current_user
from app.schemas import ProductCreate, ProductOut, ProductUpdate

router = APIRouter(
    prefix="/api/v1/products",
    tags=["products"],
    dependencies=[Depends(get_current_user)],
)


def _get_or_404(product_id: int) -> dict:
    row = db.query_one(
        "SELECT id, sku, name, price, description, created_at FROM products WHERE id = ?",
        (product_id,),
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if row.get("price") is not None:
        row["price"] = db.truncate_number(row["price"])
    return row


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(body: ProductCreate) -> dict:
    if db.query_one("SELECT id FROM products WHERE sku = ?", (body.sku,)):
        raise HTTPException(status_code=409, detail="SKU already exists")
    product_id = db.insert_returning_id(
        "INSERT INTO products (sku, name, price, description) "
        "VALUES (?, ?, ?, ?) RETURNING id",
        (body.sku, body.name, body.price, body.description),
    )
    return _get_or_404(product_id)


@router.get("", response_model=list[ProductOut])
def list_products(
    q: str | None = Query(default=None, max_length=200),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[dict]:
    where, params = "", []
    if q:
        where = f"WHERE {db.ilike('name')} OR {db.ilike('sku')}"
        params = [f"%{q}%", f"%{q}%"]
    rows = db.query(
        f"SELECT id, sku, name, price, description, created_at FROM products {where} "
        "ORDER BY id LIMIT ? OFFSET ?",
        (*params, limit, skip),
    )
    for row in rows:
        row["price"] = db.truncate_number(row["price"])
    return rows


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: int) -> dict:
    return _get_or_404(product_id)


@router.put("/{product_id}", response_model=ProductOut)
def update_product(product_id: int, body: ProductUpdate) -> dict:
    _get_or_404(product_id)
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return _get_or_404(product_id)
    if "sku" in fields and db.query_one(
        "SELECT id FROM products WHERE sku = ? AND id != ?", (fields["sku"], product_id)
    ):
        raise HTTPException(status_code=409, detail="SKU already exists")
    set_clause = ", ".join(f"{col} = ?" for col in fields)
    db.execute(
        f"UPDATE products SET {set_clause} WHERE id = ?", (*fields.values(), product_id)
    )
    return _get_or_404(product_id)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: int) -> Response:
    _get_or_404(product_id)
    used = db.scalar(
        "SELECT COUNT(*) FROM order_items WHERE product_id = ?", (product_id,)
    )
    if used:
        raise HTTPException(
            status_code=409, detail="Cannot delete product referenced by orders"
        )
    db.execute("DELETE FROM stock WHERE product_id = ?", (product_id,))
    db.execute("DELETE FROM products WHERE id = ?", (product_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
