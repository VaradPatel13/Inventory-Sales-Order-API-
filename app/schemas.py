"""Pydantic v2 request/response models."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------- auth ----

class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=1, max_length=120)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=72)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ----------------------------------------------------------- customers ----

class CustomerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=40)


class CustomerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=40)


class CustomerOut(BaseModel):
    id: int
    name: str
    email: str | None
    phone: str | None
    created_at: datetime


# ------------------------------------------------------------ products ----

class ProductCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    price: float = Field(gt=0)
    description: str = Field(default="", max_length=2000)


class ProductUpdate(BaseModel):
    sku: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    price: float | None = Field(default=None, gt=0)
    description: str | None = Field(default=None, max_length=2000)


class ProductOut(BaseModel):
    id: int
    sku: str
    name: str
    price: float
    description: str
    created_at: datetime


# --------------------------------------------------------------- stock ----

class StockCreate(BaseModel):
    product_id: int
    quantity: int = Field(ge=0)
    low_stock_threshold: int = Field(default=10, ge=0)


class StockUpdate(BaseModel):
    quantity: int | None = Field(default=None, ge=0)
    low_stock_threshold: int | None = Field(default=None, ge=0)


class StockAdjust(BaseModel):
    delta: int = Field(description="Positive to receive stock, negative to write off")


class StockOut(BaseModel):
    product_id: int
    product_sku: str
    product_name: str
    quantity: int
    low_stock_threshold: int
    is_low_stock: bool
    updated_at: datetime


# -------------------------------------------------------------- orders ----

class OrderItemIn(BaseModel):
    product_id: int
    quantity: int = Field(ge=1)


class OrderCreate(BaseModel):
    customer_id: int
    items: list[OrderItemIn] = Field(min_length=1, max_length=100)


class OrderItemOut(BaseModel):
    product_id: int
    product_name: str
    quantity: int
    unit_price: float
    line_total: float


class OrderOut(BaseModel):
    id: int
    customer_id: int
    customer_name: str
    status: Literal["confirmed", "cancelled"]
    total_amount: float
    created_at: datetime
    cancelled_at: datetime | None = None
    items: list[OrderItemOut]


class OrderListItem(BaseModel):
    id: int
    customer_id: int
    customer_name: str
    status: str
    total_amount: float
    created_at: datetime
    items_count: int


# ------------------------------------------------------------- reports ----

class SalesByProductRow(BaseModel):
    product_id: int
    sku: str
    product_name: str
    units_sold: int
    revenue: float


class RevenueByCustomerRow(BaseModel):
    customer_id: int
    customer_name: str
    orders_count: int
    total_spent: float


class DailySalesRow(BaseModel):
    day: str
    orders_count: int
    revenue: float


class LowStockRow(BaseModel):
    product_id: int
    sku: str
    product_name: str
    quantity: int
    low_stock_threshold: int
    shortage: int


class HealthResponse(BaseModel):
    status: str
    dialect: str
