"""Reporting endpoints — pure SQL joins + aggregations, no app-side number crunching."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app import db
from app.deps import get_current_user
from app.schemas import DailySalesRow, LowStockRow, RevenueByCustomerRow, SalesByProductRow

router = APIRouter(
    prefix="/api/v1/reports",
    tags=["reports"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/sales-by-product", response_model=list[SalesByProductRow])
def sales_by_product() -> list[dict]:
    """Units/revenue per product: LEFT JOIN so zero-sale products still appear."""
    rows = db.query(
        "SELECT p.id AS product_id, p.sku, p.name AS product_name, "
        "COALESCE(SUM(oi.quantity), 0) AS units_sold, "
        "COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS revenue "
        "FROM products p "
        "LEFT JOIN order_items oi ON oi.product_id = p.id "
        "LEFT JOIN orders o ON o.id = oi.order_id AND o.status = 'confirmed' "
        "GROUP BY p.id, p.sku, p.name "
        "ORDER BY revenue DESC, units_sold DESC, p.sku"
    )
    for row in rows:
        row["revenue"] = db.truncate_number(row["revenue"])
    return rows


@router.get("/revenue-by-customer", response_model=list[RevenueByCustomerRow])
def revenue_by_customer() -> list[dict]:
    """Spend per customer across confirmed orders (joins + GROUP BY)."""
    rows = db.query(
        "SELECT c.id AS customer_id, c.name AS customer_name, "
        "COUNT(DISTINCT o.id) AS orders_count, "
        "COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS total_spent "
        "FROM customers c "
        "JOIN orders o ON o.customer_id = c.id AND o.status = 'confirmed' "
        "JOIN order_items oi ON oi.order_id = o.id "
        "GROUP BY c.id, c.name "
        "ORDER BY total_spent DESC, c.name"
    )
    for row in rows:
        row["total_spent"] = db.truncate_number(row["total_spent"])
    return rows


@router.get("/daily-sales", response_model=list[DailySalesRow])
def daily_sales(
    limit: int = Query(default=30, ge=1, le=365),
) -> list[dict]:
    """Order count + revenue per day (date truncation done in SQL per dialect)."""
    rows = db.query(
        f"SELECT {db.date_expr('o.created_at')} AS day, "
        "COUNT(DISTINCT o.id) AS orders_count, "
        "COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS revenue "
        "FROM orders o JOIN order_items oi ON oi.order_id = o.id "
        "WHERE o.status = 'confirmed' "
        "GROUP BY day ORDER BY day DESC LIMIT ?",
        (limit,),
    )
    for row in rows:
        row["revenue"] = db.truncate_number(row["revenue"])
    return rows


@router.get("/low-stock", response_model=list[LowStockRow])
def low_stock_report() -> list[dict]:
    """Stock at/below threshold with computed shortage — join + WHERE + sort."""
    return db.query(
        "SELECT p.id AS product_id, p.sku, p.name AS product_name, "
        "s.quantity, s.low_stock_threshold, "
        "(s.low_stock_threshold - s.quantity) AS shortage "
        "FROM stock s JOIN products p ON p.id = s.product_id "
        "WHERE s.quantity <= s.low_stock_threshold "
        "ORDER BY shortage DESC, p.sku"
    )
