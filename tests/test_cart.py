"""
Failing tests for all 5 cart API bugs.
Run: pytest tests/ -v
All tests should FAIL on the original code.
All tests should PASS after you fix the bugs.
"""
import threading
import pytest
from fastapi.testclient import TestClient

from app.main import app, PRODUCTS, CARTS, ORDERS, DISCOUNT_CODES

client = TestClient(app)
ALICE_HEADERS = {"Authorization": "Bearer token-alice"}
BOB_HEADERS = {"Authorization": "Bearer token-bob"}


@pytest.fixture(autouse=True)
def reset_state():
    """Reset all in-memory state before each test."""
    PRODUCTS["p1"]["stock"] = 10
    PRODUCTS["p2"]["stock"] = 50
    PRODUCTS["p3"]["stock"] = 25
    CARTS.clear()
    ORDERS.clear()
    yield


# ── BUG-1: Race condition — inventory not atomic ──────────────────────────────
class TestBug1RaceCondition:
    def test_concurrent_requests_cannot_oversell(self):
        """
        Two concurrent requests for the last 5 units must not result in 10 units sold.
        BUG: stock is read and written without a lock, so both threads see stock=10
        and both succeed, selling 10 units when only 5 are available.
        """
        PRODUCTS["p1"]["stock"] = 5
        results = []

        def buy():
            r = client.post("/cart/items", json={"product_id": "p1", "quantity": 5},
                            headers=ALICE_HEADERS if len(results) % 2 == 0 else BOB_HEADERS)
            results.append(r.status_code)

        t1 = threading.Thread(target=buy)
        t2 = threading.Thread(target=buy)
        t1.start(); t2.start()
        t1.join(); t2.join()

        # Exactly one should succeed (200) and one should fail (409)
        assert sorted(results) == [200, 409], (
            f"Expected [200, 409] but got {sorted(results)} — race condition not fixed"
        )

    def test_stock_decrements_correctly_after_purchase(self):
        """Stock must decrease by the exact quantity purchased."""
        initial_stock = PRODUCTS["p2"]["stock"]
        client.post("/cart/items", json={"product_id": "p2", "quantity": 3}, headers=ALICE_HEADERS)
        assert PRODUCTS["p2"]["stock"] == initial_stock - 3


# ── BUG-2: No product existence check ────────────────────────────────────────
class TestBug2ProductValidation:
    def test_adding_nonexistent_product_returns_404(self):
        """
        Adding a product that doesn't exist must return HTTP 404.
        BUG: app does `PRODUCTS[req.product_id]` which raises an unhandled KeyError (500).
        """
        r = client.post("/cart/items",
                        json={"product_id": "p999-nonexistent", "quantity": 1},
                        headers=ALICE_HEADERS)
        assert r.status_code == 404, f"Expected 404, got {r.status_code}"
        assert "not found" in r.json().get("detail", "").lower()

    def test_adding_valid_product_returns_200(self):
        r = client.post("/cart/items", json={"product_id": "p1", "quantity": 1},
                        headers=ALICE_HEADERS)
        assert r.status_code == 200


# ── BUG-3: Expired discount codes accepted ────────────────────────────────────
class TestBug3DiscountExpiry:
    def test_expired_discount_code_must_be_rejected(self):
        """
        SAVE10 expired in 2020. It must return 400.
        BUG: discount is applied to cart BEFORE the expiry check, then the check
        raises 400 — but the discount is already written to the cart.
        """
        client.post("/cart/items", json={"product_id": "p1", "quantity": 1},
                    headers=ALICE_HEADERS)
        r = client.post("/cart/discount", json={"code": "SAVE10"}, headers=ALICE_HEADERS)
        assert r.status_code == 400, f"Expected 400 for expired code, got {r.status_code}"

    def test_expired_code_not_applied_to_cart(self):
        """Even after 400, the expired discount must NOT be on the cart."""
        client.post("/cart/items", json={"product_id": "p1", "quantity": 1},
                    headers=ALICE_HEADERS)
        client.post("/cart/discount", json={"code": "SAVE10"}, headers=ALICE_HEADERS)
        cart = client.get("/cart", headers=ALICE_HEADERS).json()
        assert cart.get("discount") is None, "Expired discount code must not be applied"

    def test_valid_discount_code_works(self):
        client.post("/cart/items", json={"product_id": "p1", "quantity": 1},
                    headers=ALICE_HEADERS)
        r = client.post("/cart/discount", json={"code": "SAVE20"}, headers=ALICE_HEADERS)
        assert r.status_code == 200
        assert r.json()["discount"]["code"] == "SAVE20"


# ── BUG-4: Total not recalculated on item removal ────────────────────────────
class TestBug4TotalRecalculation:
    def test_total_updates_after_removing_item(self):
        """
        After removing an item, total must reflect only remaining items.
        BUG: _recalculate_total is not called in remove_item.
        """
        client.post("/cart/items", json={"product_id": "p1", "quantity": 1},
                    headers=ALICE_HEADERS)
        client.post("/cart/items", json={"product_id": "p2", "quantity": 2},
                    headers=ALICE_HEADERS)

        cart_before = client.get("/cart", headers=ALICE_HEADERS).json()
        expected_before = round(999.99 + 29.99 * 2, 2)
        assert abs(cart_before["total"] - expected_before) < 0.01

        # Remove the laptop
        client.delete("/cart/items/p1", headers=ALICE_HEADERS)
        cart_after = client.get("/cart", headers=ALICE_HEADERS).json()
        expected_after = round(29.99 * 2, 2)
        assert abs(cart_after["total"] - expected_after) < 0.01, (
            f"Total after removal should be {expected_after}, got {cart_after['total']}"
        )


# ── BUG-5: Order confirmation missing auth check ──────────────────────────────
class TestBug5OrderAuthRequired:
    def test_confirm_order_requires_authentication(self):
        """
        POST /cart/confirm must require a valid Bearer token.
        BUG: no `Depends(get_current_user)` on the endpoint — anyone can call it.
        """
        r = client.post("/cart/confirm", json={"shipping_address": "123 Hacker St"})
        assert r.status_code == 401, (
            f"Expected 401 for unauthenticated order confirm, got {r.status_code}"
        )

    def test_confirm_order_works_when_authenticated(self):
        """Authenticated user with items in cart can confirm successfully."""
        client.post("/cart/items", json={"product_id": "p2", "quantity": 1},
                    headers=ALICE_HEADERS)
        r = client.post("/cart/confirm",
                        json={"shipping_address": "42 Real St"},
                        headers=ALICE_HEADERS)
        assert r.status_code == 200
        assert "order_id" in r.json()
