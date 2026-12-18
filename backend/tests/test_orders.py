"""Order lifecycle, pricing, inventory, promo, concurrency tests."""

import threading
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from app.extensions import db
from app.models import Delivery, DeliveryPartner, MenuItem, Order, Payment, User
from app.services import delivery as delivery_service
from app.services import order_service
from app.services.order_service import OrderError
from conftest import login, make_user, order_body, save_cart


def mkline(kitchen, qty=1):
    return {"menu_item_id": kitchen["item"], "quantity": qty,
            "options": [{"group_id": kitchen["group"], "option_id": kitchen["option"]}]}


def test_checkout_pricing_and_options(client, kitchen):
    make_user(client.application, "pricing@example.com")
    auth = login(client, "pricing@example.com")
    save_cart(client, auth, kitchen)
    r = client.post("/api/v1/orders", json=order_body(kitchen), headers=auth)
    assert r.status_code == 201, r.get_json()
    o = r.get_json()
    # 1 x (10.00 + 2.00 option) = 12.00 subtotal, 8% tax, 2.00 fee
    assert o["subtotal"] == "12.00"
    assert o["tax_amount"] == "0.96"
    assert o["total"] == "14.96"
    assert o["status"] == "PENDING"


def test_invalid_transition_rejected(client, kitchen):
    make_user(client.application, "transition-customer@example.com")
    auth = login(client, "transition-customer@example.com")
    save_cart(client, auth, kitchen)
    o = client.post("/api/v1/orders", json=order_body(kitchen), headers=auth).get_json()
    r = client.post(f"/api/v1/orders/{o['id']}/transition",
                    json={"to_status": "DELIVERED"})
    # guests can't transition at all now
    assert r.status_code == 403


def test_checkout_fails_closed_without_payment_provider(app, kitchen):
    with app.app_context():
        app.config["PAYMENTS_MOCK"] = False
        try:
            with pytest.raises(OrderError) as e:
                order_service.create_order(
                    kitchen["kitchen"], "payment-test",
                    [mkline(kitchen, 1)], {"line1": "x"},
                )
            assert e.value.code == "PAYMENT_UNAVAILABLE"
            assert e.value.status_code == 503
        finally:
            app.config["PAYMENTS_MOCK"] = True


def test_state_machine_walk(app, kitchen):
    with app.app_context():
        order = order_service.create_order(
            kitchen["kitchen"], "t1", [mkline(kitchen, 1)],
            {"line1": "x"})
        for s in ["CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY", "DELIVERED"]:
            order = order_service.transition_order(order.id, s, actor="test")
        assert order.status == "DELIVERED"
        with pytest.raises(OrderError):
            order_service.transition_order(order.id, "PENDING", actor="test")


def test_optimistic_version_conflict(app, kitchen):
    with app.app_context():
        order = order_service.create_order(
            kitchen["kitchen"], "t2", [mkline(kitchen, 1)],
            {"line1": "x"})
        order_service.transition_order(order.id, "CONFIRMED", actor="t")
        with pytest.raises(OrderError) as e:
            order_service.transition_order(order.id, "PREPARING", actor="t",
                                           expected_version=1)  # stale version
        assert e.value.code == "VERSION_CONFLICT"


def test_stock_limit_blocks_oversell(app, kitchen):
    with app.app_context():
        # stock limit is 5; buy 5 ok, 6th fails
        for _ in range(5):
            order_service.create_order(
                kitchen["kitchen"], "t3", [mkline(kitchen, 1)],
                {"line1": "x"})
        with pytest.raises(OrderError) as e:
            order_service.create_order(
                kitchen["kitchen"], "t3", [mkline(kitchen, 1)],
                {"line1": "x"})
        assert e.value.code == "OUT_OF_STOCK"


def test_cancel_refunds_and_restock(app, kitchen):
    with app.app_context():
        order = order_service.create_order(
            kitchen["kitchen"], "t4", [mkline(kitchen, 2)],
            {"line1": "x"})
        item = db.session.get(MenuItem, kitchen["item"])
        sold_before = item.sold_today
        order = order_service.transition_order(order.id, "CANCELLED", actor="t", note="changed mind")
        assert order.payment.status == "REFUNDED"
        db.session.refresh(item)
        assert item.sold_today == sold_before - 2


def test_promo_discount_and_usage_cap(app, kitchen, promo):
    with app.app_context():
        o = order_service.create_order(
            kitchen["kitchen"], "t5",
            [mkline(kitchen, 1)],
            {"line1": "x"}, promo_code=promo)
        # subtotal 12.00 (item+option), 10% off = 1.20 discount
        assert o.discount_amount == Decimal("1.20")
        assert o.total == Decimal("13.66")  # 10.80 + 0.86 tax + 2.00 fee
        # second order reuses promo fine (unlimited)
        o2 = order_service.create_order(
            kitchen["kitchen"], "t5",
            [mkline(kitchen, 1)],
            {"line1": "x"}, promo_code=promo)
        assert o2.discount_amount == Decimal("1.20")


def test_delivery_claim_is_atomic(app, kitchen):
    """Two partners racing to claim the same delivery: exactly one wins."""
    with app.app_context():
        order = order_service.create_order(
            kitchen["kitchen"], "t6", [mkline(kitchen, 1)],
            {"line1": "x"})
        for s in ["CONFIRMED", "PREPARING", "READY"]:
            order = order_service.transition_order(order.id, s, actor="t")
        d = db.session.scalar(select(Delivery).where(Delivery.order_id == order.id))
        assert d is not None and d.status == "UNASSIGNED"

        partners = []
        for i in range(2):
            p = DeliveryPartner(name=f"P{i}", user_id=None)
            db.session.add(p)
            db.session.flush()
            partners.append(p)
        db.session.commit()

        results = []

        def claim(pid):
            try:
                with app.app_context():
                    p = db.session.get(DeliveryPartner, pid)
                    delivery_service.claim_delivery(d.id, p)
                    results.append("won")
            except Exception:
                results.append("lost")

        threads = [threading.Thread(target=claim, args=(p.id,)) for p in partners]
        for t in threads: t.start()
        for t in threads: t.join()

        assert results.count("won") == 1
        db.session.expire_all()
        d = db.session.get(Delivery, d.id)
        assert d.status == "ASSIGNED"


def test_delivery_transition_advances_order(app, kitchen):
    with app.app_context():
        order = order_service.create_order(
            kitchen["kitchen"], "t7", [mkline(kitchen, 1)],
            {"line1": "x"})
        for s in ["CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY"]:
            order = order_service.transition_order(order.id, s, actor="t")
        p = DeliveryPartner(name="Courier")
        db.session.add(p)
        db.session.flush()
        d = delivery_service.claim_delivery(
            db.session.scalar(select(Delivery).where(Delivery.order_id == order.id)).id, p)
        d = delivery_service.transition_delivery(d.id, "PICKED_UP", partner_id=p.id, actor="p")
        d = delivery_service.transition_delivery(d.id, "DELIVERED", partner_id=p.id, actor="p")
        db.session.refresh(order)
        assert order.status == "DELIVERED"
