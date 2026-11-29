"""Customer CRUD — handwritten SQL, delete guarded against existing orders."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app import db
from app.deps import get_current_user
from app.schemas import CustomerCreate, CustomerOut, CustomerUpdate

router = APIRouter(
    prefix="/api/v1/customers",
    tags=["customers"],
    dependencies=[Depends(get_current_user)],
)


def _get_or_404(customer_id: int) -> dict:
    row = db.query_one(
        "SELECT id, name, email, phone, created_at FROM customers WHERE id = ?",
        (customer_id,),
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return row


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(body: CustomerCreate) -> dict:
    if body.email:
        if db.query_one("SELECT id FROM customers WHERE email = ?", (body.email,)):
            raise HTTPException(status_code=409, detail="Customer email already exists")
    customer_id = db.insert_returning_id(
        "INSERT INTO customers (name, email, phone) VALUES (?, ?, ?) RETURNING id",
        (body.name, body.email, body.phone),
    )
    return _get_or_404(customer_id)


@router.get("", response_model=list[CustomerOut])
def list_customers(
    q: str | None = Query(default=None, max_length=120),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[dict]:
    where, params = "", []
    if q:
        where = f"WHERE {db.ilike('name')} OR {db.ilike('email')}"
        params = [f"%{q}%", f"%{q}%"]
    return db.query(
        f"SELECT id, name, email, phone, created_at FROM customers {where} "
        "ORDER BY id LIMIT ? OFFSET ?",
        (*params, limit, skip),
    )


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(customer_id: int) -> dict:
    return _get_or_404(customer_id)


@router.put("/{customer_id}", response_model=CustomerOut)
def update_customer(customer_id: int, body: CustomerUpdate) -> dict:
    _get_or_404(customer_id)
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return _get_or_404(customer_id)
    if fields.get("email") is not None:
        clash = db.query_one(
            "SELECT id FROM customers WHERE email = ? AND id != ?", (fields["email"], customer_id)
        )
        if clash:
            raise HTTPException(status_code=409, detail="Customer email already exists")
    set_clause = ", ".join(f"{col} = ?" for col in fields)
    db.execute(
        f"UPDATE customers SET {set_clause} WHERE id = ?",
        (*fields.values(), customer_id),
    )
    return _get_or_404(customer_id)


@router.delete("/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_customer(customer_id: int) -> Response:
    _get_or_404(customer_id)
    order_count = db.scalar(
        "SELECT COUNT(*) FROM orders WHERE customer_id = ?", (customer_id,)
    )
    if order_count:
        raise HTTPException(
            status_code=409, detail="Cannot delete customer with existing orders"
        )
    db.execute("DELETE FROM customers WHERE id = ?", (customer_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
