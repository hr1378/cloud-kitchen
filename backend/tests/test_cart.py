"""Customer cart ownership and legacy-data isolation."""

import uuid

from app.extensions import get_redis
from conftest import login, make_user


def test_customer_carts_are_isolated(client, app, kitchen):
    suffix = uuid.uuid4().hex
    user_a = make_user(app, f"cart-a-{suffix}@example.test")
    user_b = make_user(app, f"cart-b-{suffix}@example.test")
    headers_a = login(client, f"cart-a-{suffix}@example.test")
    headers_b = login(client, f"cart-b-{suffix}@example.test")
    item = {
        "menu_item_id": kitchen["item"], "quantity": 2,
        "options": [], "name": "Test Burger", "unit_price": "10.00",
    }

    saved = client.put("/api/v1/orders/cart", json={
        "kitchen_id": kitchen["kitchen"], "items": [item],
    }, headers=headers_a)
    assert saved.status_code == 200, saved.get_json()
    assert saved.get_json()["owner_user_id"] == user_a

    cart_a = client.get("/api/v1/orders/cart", headers=headers_a)
    cart_b = client.get("/api/v1/orders/cart", headers=headers_b)
    assert cart_a.status_code == 200
    assert cart_a.get_json()["items"][0]["quantity"] == 2
    assert cart_b.status_code == 200
    assert cart_b.get_json() == {"kitchen_id": None, "items": []}

    get_redis().delete(f"cart:user:{user_a}", f"cart:user:{user_b}")


def test_unowned_legacy_cart_is_discarded(client, app):
    suffix = uuid.uuid4().hex
    user_id = make_user(app, f"legacy-cart-{suffix}@example.test")
    headers = login(client, f"legacy-cart-{suffix}@example.test")
    key = f"cart:user:{user_id}"
    get_redis().set(key, '{"kitchen_id": 1, "items": [{"menu_item_id": 1}]}')

    response = client.get("/api/v1/orders/cart", headers=headers)

    assert response.status_code == 200
    assert response.get_json() == {"kitchen_id": None, "items": []}
    assert get_redis().get(key) is None
