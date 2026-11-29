"""FastAPI application entrypoint."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import config, db, schema
from app.routers import auth, customers, orders, products, reports, stock
from app.schemas import HealthResponse

logger = logging.getLogger("inventory-api")


def _startup() -> None:
    if config.JWT_SECRET == "dev-secret-change-me-in-production":
        logger.warning("JWT_SECRET is not set — set it before deploying to production.")
    if config.AUTO_CREATE_SCHEMA:
        count = schema.create_schema(db.dialect())
        logger.info("Schema ensured (%s statements, dialect=%s)", count, db.dialect())


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    _startup()
    yield


app = FastAPI(
    title="Inventory & Sales Order API",
    version="1.0.0",
    description=(
        "FastAPI + PostgreSQL API for customers, products, stock and orders. "
        "Handwritten SQL, transactional stock updates with rollback, JWT auth, "
        "indexed schema and SQL reporting endpoints."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(customers.router)
app.include_router(products.router)
app.include_router(stock.router)
app.include_router(orders.router)
app.include_router(reports.router)


@app.get("/", tags=["meta"])
def root() -> dict:
    return {"name": app.title, "version": app.version, "docs": "/docs"}


@app.get("/health", response_model=HealthResponse, tags=["meta"])
def health() -> dict:
    db.query_one("SELECT 1 AS ok")
    return {"status": "healthy", "dialect": db.dialect()}
