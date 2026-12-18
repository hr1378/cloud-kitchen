import sys
from pathlib import Path

# Keep tests importable whether pytest is launched from `backend/` or the
# repository root (for example `pytest -q backend/tests`).
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import pytest
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.models import (
    Brand, DeliveryPartner, ItemOption, ItemOptionGroup, Kitchen, MenuCategory,
    MenuItem, Promotion, User,
)
from werkzeug.security import generate_password_hash


@pytest.fixture(scope="session")
def app():
    from app.config import TestingConfig
    app = create_app(TestingConfig)
    with app.app_context():
        db.drop_all()
        db.create_all()
    yield app


@pytest.fixture(autouse=True)
def _clear_rate_limits(request):
    """Login rate-limit keys live in Redis and persist across tests."""
    if request.node.get_closest_marker("unit"):
        yield
        return
    app = request.getfixturevalue("app")
    from app.extensions import get_redis
    try:
        r = get_redis()
        for k in r.scan_iter("rl:*"):
            r.delete(k)
    except Exception:
        pass
    yield


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def kitchen(app):
    """A kitchen with one priced item + required option group."""
    with app.app_context():
        brand = Brand(name="TestBrand", slug=f"tb-{Brand.query.count()}")
        db.session.add(brand)
        db.session.flush()
        k = Kitchen(
            brand_id=brand.id, name="Test Kitchen", slug=f"tk-{Kitchen.query.count()}",
            address="1 Test St", is_open=True, delivery_fee=Decimal("2.00"),
            min_order_amount=Decimal("0"),
            max_concurrent_orders=100, avg_prep_minutes=10,
            latitude=40.0, longitude=-74.0, service_radius_km=10.0,
        )
        db.session.add(k)
        db.session.flush()
        cat = MenuCategory(kitchen_id=k.id, name="Mains", sort_order=0)
        db.session.add(cat)
        db.session.flush()
        item = MenuItem(
            kitchen_id=k.id, category_id=cat.id, name="Test Burger",
            price=Decimal("10.00"), prep_time_minutes=10,
            daily_stock_limit=5, dietary_tags=["spicy"],
        )
        db.session.add(item)
        db.session.flush()
        grp = ItemOptionGroup(item_id=item.id, name="Size", min_select=1, max_select=1)
        db.session.add(grp)
        db.session.flush()
        opt = ItemOption(group_id=grp.id, name="Large", price_delta=Decimal("2.00"))
        db.session.add(opt)
        db.session.commit()
        ids = {"kitchen": k.id, "item": item.id, "group": grp.id, "option": opt.id}
    yield ids


@pytest.fixture()
def promo(app):
    with app.app_context():
        p = Promotion(code=f"TEST{Promotion.query.count()}", percent_off=Decimal("10"))
        db.session.add(p)
        db.session.commit()
        code = p.code
    yield code


def make_user(app, email, role="customer", password="password123", kitchen_id=None):
    with app.app_context():
        u = User(email=email, password_hash=generate_password_hash(password),
                 role=role, kitchen_id=kitchen_id)
        db.session.add(u)
        db.session.commit()
        return u.id


def login(client, email, password="password123"):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.get_json()['token']}"}


def save_cart(client, headers, kitchen, qty=1):
    response = client.put("/api/v1/orders/cart", json={
        "kitchen_id": kitchen["kitchen"],
        "items": [{
            "menu_item_id": kitchen["item"], "quantity": qty,
            "options": [{"group_id": kitchen["group"], "option_id": kitchen["option"]}],
            "name": "Test Burger", "unit_price": "12.00",
        }],
    }, headers=headers)
    assert response.status_code == 200, response.get_json()


def order_body(kitchen, qty=1, promo=None):
    b = {
        "kitchen_id": kitchen["kitchen"],
        "customer_ref": "test-customer",
        "items": [{
            "menu_item_id": kitchen["item"], "quantity": qty,
            "options": [{"group_id": kitchen["group"], "option_id": kitchen["option"]}],
        }],
        "delivery_address": {"line1": "1 Test St", "city": "Testville", "zip": "10001"},
    }
    if promo:
        b["promo_code"] = promo
    return b
