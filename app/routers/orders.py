"""Orders — the transactional core.

POST /api/v1/orders guarantees the stock invariant:
  * BEGIN
  * lock stock rows (FOR UPDATE on Postgres)
  * validate: customer, products, duplicate lines, stock sufficiency
  * insert order + items, deduct stock — all inside ONE transaction
  * any failure -> ROLLBACK (nothing is partially applied)

PATCH /{id}/cancel restores the deducted stock atomically.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app import db
from app.deps import get_current_user
from app.schemas import OrderCreate, OrderListItem, OrderOut

router = APIRouter(
    prefix="/api/v1/orders",
    tags=["orders"],
    dependencies=[Depends(get_current_user)],
)


def _fetch_order(order_id: int, conn=None) -> dict:
    order = db.query_one(
        "SELECT o.id, o.customer_id, c.name AS customer_name, o.status, "
        "o.total_amount, o.created_at, o.cancelled_at "
        "FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.id = ?",
        (order_id,),
        conn,
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    order["total_amount"] = db.truncate_number(order["total_amount"])
    items = db.query(
        "SELECT oi.product_id, p.name AS product_name, oi.quantity, "
        "oi.unit_price, (oi.quantity * oi.unit_price) AS line_total "
        "FROM order_items oi JOIN products p ON p.id = oi.product_id "
        "WHERE oi.order_id = ? ORDER BY oi.product_id",
        (order_id,),
        conn,
    )
    for item in items:
        item["unit_price"] = db.truncate_number(item["unit_price"])
        item["line_total"] = db.truncate_number(item["line_total"])
    order["items"] = items
    return order


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def place_order(body: OrderCreate) -> dict:
    product_ids = [i.product_id for i in body.items]
    if len(set(product_ids)) != len(product_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Duplicate product_id in order items",
        )

    with db.transaction() as conn:
        customer = db.query_one(
            "SELECT id FROM customers WHERE id = ?", (body.customer_id,), conn
        )
        if customer is None:
            raise HTTPException(status_code=404, detail="Customer not found")

        placeholders = ", ".join("?" for _ in product_ids)
        products = {
            p["id"]: p
            for p in db.query(
                f"SELECT id, price FROM products WHERE id IN ({placeholders})",
                product_ids,
                conn,
            )
        }
        missing = [pid for pid in product_ids if pid not in products]
        if missing:
            raise HTTPException(
                status_code=404, detail=f"Products not found: {missing}"
            )

        stock_rows = {
            s["product_id"]: s
            for s in db.query(
                f"SELECT product_id, quantity FROM stock "
                f"WHERE product_id IN ({placeholders}) "
                f"ORDER BY product_id{db.for_update('')}",
                product_ids,
                conn,
            )
        }
        for item in body.items:
            stock = stock_rows.get(item.product_id)
            if stock is None:
                raise HTTPException(
                    status_code=409,
                    detail=f"No stock record for product {item.product_id}",
                )
            if stock["quantity"] < item.quantity:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Insufficient stock for product {item.product_id}: "
                        f"requested {item.quantity}, available {stock['quantity']}"
                    ),
                )

        total = sum(
            float(products[i.product_id]["price"]) * i.quantity for i in body.items
        )
        order_id = db.insert_returning_id(
            "INSERT INTO orders (customer_id, status, total_amount) "
            "VALUES (?, 'confirmed', ?) RETURNING id",
            (body.customer_id, total),
            conn,
        )
        for item in body.items:
            db.execute(
                "INSERT INTO order_items (order_id, product_id, quantity, unit_price) "
                "VALUES (?, ?, ?, ?)",
                (order_id, item.product_id, item.quantity, products[item.product_id]["price"]),
                conn,
            )
            db.execute(
                "UPDATE stock SET quantity = quantity - ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE product_id = ?",
                (item.quantity, item.product_id),
                conn,
            )

    return _fetch_order(order_id)


@router.get("", response_model=list[OrderListItem])
def list_orders(
    customer_id: int | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[dict]:
    where, params = [], []
    if customer_id is not None:
        where.append("o.customer_id = ?")
        params.append(customer_id)
    if status_filter:
        where.append("o.status = ?")
        params.append(status_filter)
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    orders = db.query(
        "SELECT o.id, o.customer_id, c.name AS customer_name, o.status, "
        "o.total_amount, o.created_at, "
        "(SELECT COUNT(*) FROM order_items oi WHERE oi.order_id = o.id) AS items_count "
        "FROM orders o JOIN customers c ON c.id = o.customer_id "
        f"{where_sql} ORDER BY o.created_at DESC, o.id DESC LIMIT ? OFFSET ?",
        (*params, limit, skip),
    )
    for order in orders:
        order["total_amount"] = db.truncate_number(order["total_amount"])
    return orders


@router.get("/{order_id}", response_model=OrderOut)
def get_order(order_id: int) -> dict:
    return _fetch_order(order_id)


@router.patch("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(order_id: int) -> dict:
    """Cancel + restore stock — one transaction, or nothing changes."""
    with db.transaction() as conn:
        order = db.query_one(
            "SELECT id, status FROM orders WHERE id = ?" + db.for_update(""),
            (order_id,),
            conn,
        )
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order["status"] == "cancelled":
            raise HTTPException(status_code=400, detail="Order already cancelled")

        items = db.query(
            "SELECT product_id, quantity FROM order_items WHERE order_id = ?",
            (order_id,),
            conn,
        )
        for item in items:
            db.execute(
                "UPDATE stock SET quantity = quantity + ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE product_id = ?",
                (item["quantity"], item["product_id"]),
                conn,
            )
        db.execute(
            "UPDATE orders SET status = 'cancelled', cancelled_at = CURRENT_TIMESTAMP "
            "WHERE id = ?",
            (order_id,),
            conn,
        )
    return _fetch_order(order_id)
