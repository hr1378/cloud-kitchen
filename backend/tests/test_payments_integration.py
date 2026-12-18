"""API + Postgres + Redis payment lifecycle tests; Stripe network is mocked."""
import uuid

import pytest

from app.extensions import db
from app.models import MenuItem, Order, OutboxEvent
from app.services import order_service
from conftest import login, make_user, save_cart

pytestmark = pytest.mark.integration


def _checkout(client, app, kitchen, monkeypatch, suffix):
    email = f"stripe-{suffix}@example.test"
    make_user(app, email)
    auth = login(client, email)
    save_cart(client, auth, kitchen)
    monkeypatch.setitem(app.config, "PAYMENTS_MOCK", False)
    monkeypatch.setitem(app.config, "STRIPE_SECRET_KEY", "sk_test_ci")
    monkeypatch.setitem(app.config, "STRIPE_WEBHOOK_SECRET", "whsec_ci")
    monkeypatch.setitem(app.config, "STRIPE_SUCCESS_URL", "https://orders.example.test/orders/checkout?payment=success")
    monkeypatch.setitem(app.config, "STRIPE_CANCEL_URL", "https://orders.example.test/cart?payment=cancelled")
    monkeypatch.setattr(order_service.payments, "create_checkout_session", lambda order, key: {
        "id": f"cs_test_{suffix}", "url": f"https://checkout.stripe.test/{suffix}",
    })
    response = client.post(
        "/api/v1/orders", json={"delivery_address": {"line1": "1 Test St"}},
        headers={**auth, "Idempotency-Key": f"checkout-{suffix}"},
    )
    assert response.status_code == 201, response.get_json()
    body = response.get_json()
    return auth, body["order"]["id"], body["checkout_url"], f"cs_test_{suffix}"


def _webhook_event(event_id, event_type, order_id, session_id, *, payment_status="paid"):
    return {
        "id": event_id,
        "type": event_type,
        "data": {"object": {
            "id": session_id,
            "client_reference_id": str(order_id),
            "metadata": {"order_id": str(order_id)},
            "payment_status": payment_status,
            "amount_total": 1496,
            "currency": "usd",
            "payment_intent": f"pi_{event_id}",
        }},
    }


def test_checkout_webhook_confirms_order_once(client, app, kitchen, monkeypatch):
    suffix = uuid.uuid4().hex[:10]
    _, order_id, checkout_url, session_id = _checkout(client, app, kitchen, monkeypatch, suffix)
    assert checkout_url.startswith("https://checkout.stripe.test/")

    event = _webhook_event(f"evt_{suffix}", "checkout.session.completed", order_id, session_id)
    monkeypatch.setattr(order_service.payments, "construct_webhook_event", lambda payload, signature: event)
    first = client.post("/api/v1/payments/stripe/webhook", data=b"{}", headers={"Stripe-Signature": "sig"})
    duplicate = client.post("/api/v1/payments/stripe/webhook", data=b"{}", headers={"Stripe-Signature": "sig"})

    assert first.status_code == 200
    assert duplicate.status_code == 200
    with app.app_context():
        order = db.session.get(Order, order_id)
        assert order.status == "CONFIRMED"
        assert order.payment.status == "CAPTURED"
        assert order.payment.provider_ref == f"pi_evt_{suffix}"
        assert db.session.query(OutboxEvent).filter_by(
            event_type="order.created", aggregate_id=str(order_id)
        ).count() == 1


def test_expired_checkout_fails_order_and_releases_stock(client, app, kitchen, monkeypatch):
    suffix = uuid.uuid4().hex[:10]
    _, order_id, _, session_id = _checkout(client, app, kitchen, monkeypatch, suffix)
    event = _webhook_event(f"evt_exp_{suffix}", "checkout.session.expired", order_id, session_id,
                           payment_status="unpaid")
    monkeypatch.setattr(order_service.payments, "construct_webhook_event", lambda payload, signature: event)

    response = client.post("/api/v1/payments/stripe/webhook", data=b"{}", headers={"Stripe-Signature": "sig"})

    assert response.status_code == 200
    with app.app_context():
        order = db.session.get(Order, order_id)
        assert order.status == "FAILED"
        assert order.payment.status == "FAILED"
        assert db.session.get(MenuItem, kitchen["item"]).sold_today == 0
