"""
E-commerce Cart API — Bug Fix Challenge
======================================
This FastAPI service has 5 deliberate bugs. Find and fix all of them.
Each bug is marked with a BUG-N comment.
"""
from __future__ import annotations
import threading
import time
from datetime import datetime, timezone
from typing import Optional
from fastapi import FastAPI, HTTPException, Header, Depends
from pydantic import BaseModel

app = FastAPI(title="Cart API Bug Fix")

# ── In-memory "database" (intentionally simple so bugs are the focus) ─────────

_lock = threading.Lock()

PRODUCTS = {
    "p1": {"id": "p1", "name": "Laptop", "price": 999.99, "stock": 10},
    "p2": {"id": "p2", "name": "Mouse", "price": 29.99, "stock": 50},
    "p3": {"id": "p3", "name": "Keyboard", "price": 79.99, "stock": 25},
}

DISCOUNT_CODES = {
    "SAVE10": {"discount": 0.10, "expires_at": "2020-01-01T00:00:00"},  # expired
    "SAVE20": {"discount": 0.20, "expires_at": "2099-12-31T23:59:59"},  # valid
}

CARTS: dict[str, dict] = {}          # user_id -> cart
ORDERS: list[dict] = []              # confirmed orders

VALID_TOKENS = {"token-alice": "alice", "token-bob": "bob"}


# ── Auth helper ───────────────────────────────────────────────────────────────

def get_current_user(authorization: Optional[str] = Header(None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid token")
    token = authorization[7:]
    user = VALID_TOKENS.get(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")
    return user


# ── Schemas ───────────────────────────────────────────────────────────────────

class AddItemRequest(BaseModel):
    product_id: str
    quantity: int = 1

class ApplyDiscountRequest(BaseModel):
    code: str

class ConfirmOrderRequest(BaseModel):
    shipping_address: str


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/products")
def list_products():
    return list(PRODUCTS.values())


@app.get("/cart", dependencies=[Depends(get_current_user)])
def get_cart(user: str = Depends(get_current_user)):
    cart = CARTS.get(user, {"items": [], "discount": None, "total": 0.0})
    return cart


@app.post("/cart/items")
def add_item(req: AddItemRequest, user: str = Depends(get_current_user)):
    """Add an item to the cart."""

    # BUG-2: No validation that product exists before adding to cart
    # FIXME: Check PRODUCTS.get(req.product_id) and raise 404 if missing
    product = PRODUCTS[req.product_id]  # KeyError if not found — wrong UX + unhandled

    if req.quantity < 1:
        raise HTTPException(status_code=400, detail="Quantity must be ≥ 1")

    # BUG-1: Race condition — stock check and decrement are NOT atomic
    # FIXME: Use _lock around the entire check+decrement block
    stock = product["stock"]                         # read
    time.sleep(0.001)                                # simulate latency between read and write
    if stock < req.quantity:
        raise HTTPException(status_code=409, detail="Insufficient stock")
    product["stock"] -= req.quantity                 # write — another request may have won the race

    cart = CARTS.setdefault(user, {"items": [], "discount": None, "total": 0.0})
    for item in cart["items"]:
        if item["product_id"] == req.product_id:
            item["quantity"] += req.quantity
            break
    else:
        cart["items"].append({
            "product_id": req.product_id,
            "name": product["name"],
            "price": product["price"],
            "quantity": req.quantity,
        })

    _recalculate_total(cart)
    return cart


@app.delete("/cart/items/{product_id}")
def remove_item(product_id: str, user: str = Depends(get_current_user)):
    """Remove an item from the cart."""
    cart = CARTS.get(user, {"items": [], "discount": None, "total": 0.0})
    cart["items"] = [i for i in cart["items"] if i["product_id"] != product_id]

    # BUG-4: Total is NOT recalculated after item removal
    # FIXME: call _recalculate_total(cart) here
    return cart


@app.post("/cart/discount")
def apply_discount(req: ApplyDiscountRequest, user: str = Depends(get_current_user)):
    """Apply a discount code."""
    code = DISCOUNT_CODES.get(req.code.upper())

    # BUG-3: Discount applied BEFORE checking expiry
    # FIXME: check expiry FIRST, then apply
    cart = CARTS.setdefault(user, {"items": [], "discount": None, "total": 0.0})
    cart["discount"] = {"code": req.code.upper(), "rate": code["discount"]}  # applied without expiry check
    _recalculate_total(cart)

    if not code:
        raise HTTPException(status_code=400, detail="Invalid discount code")

    expires = datetime.fromisoformat(code["expires_at"])
    if expires < datetime.now():
        raise HTTPException(status_code=400, detail="Discount code has expired")

    return cart


@app.post("/cart/confirm")
# BUG-5: Order confirmation endpoint is missing authentication check!
# FIXME: Add `user: str = Depends(get_current_user)` parameter
def confirm_order(req: ConfirmOrderRequest):
    """Confirm the cart as an order."""
    # Without auth, we don't know which cart to confirm — use a placeholder
    user = "unknown"
    cart = CARTS.get(user, {"items": [], "discount": None, "total": 0.0})

    if not cart["items"]:
        raise HTTPException(status_code=400, detail="Cart is empty")

    order = {
        "id": f"order-{len(ORDERS) + 1}",
        "user": user,
        "items": cart["items"],
        "total": cart["total"],
        "discount": cart["discount"],
        "shipping_address": req.shipping_address,
        "confirmed_at": datetime.now(timezone.utc).isoformat(),
    }
    ORDERS.append(order)

    # Clear cart
    CARTS[user] = {"items": [], "discount": None, "total": 0.0}
    return {"order_id": order["id"], "total": order["total"]}


# ── Internal helpers ──────────────────────────────────────────────────────────

def _recalculate_total(cart: dict) -> None:
    subtotal = sum(i["price"] * i["quantity"] for i in cart["items"])
    discount_rate = cart.get("discount", {}).get("rate", 0.0) if cart.get("discount") else 0.0
    cart["total"] = round(subtotal * (1 - discount_rate), 2)
