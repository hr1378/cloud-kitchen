"""Stripe webhook endpoint. This route is authenticated by Stripe signatures."""
import logging

from flask import Blueprint, jsonify, request
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from ...extensions import db
from ...models import InboxEvent, MenuItem, Order, OrderEvent, Payment
from ...services import events
from ...services import payments as payment_service

log = logging.getLogger(__name__)
bp = Blueprint("payments", __name__, url_prefix="/payments")


def _value(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


@bp.post("/stripe/webhook")
def stripe_webhook():
    try:
        event = payment_service.construct_webhook_event(
            request.get_data(cache=False), request.headers.get("Stripe-Signature", "")
        )
    except payment_service.PaymentError:
        return jsonify({"error": "Invalid webhook signature"}), 400

    event_id = _value(event, "id")
    event_type = _value(event, "type")
    if not event_id or not event_type:
        return jsonify({"error": "Invalid event"}), 400
    claim = db.session.execute(
        pg_insert(InboxEvent)
        .values(consumer_name="stripe-webhooks", event_id=event_id)
        .on_conflict_do_nothing(constraint="uq_inbox_consumer_event")
    )
    if claim.rowcount == 0:
        db.session.rollback()
        return jsonify({"received": True, "duplicate": True}), 200

    try:
        if event_type in {
            "checkout.session.completed",
            "checkout.session.async_payment_succeeded",
            "checkout.session.async_payment_failed",
            "checkout.session.expired",
        }:
            data = _value(event, "data", {})
            session = _value(data, "object", {})
            session_id = _value(session, "id")
            metadata = _value(session, "metadata", {}) or {}
            order_id = _value(metadata, "order_id") or _value(session, "client_reference_id")
            if not session_id or not order_id:
                raise ValueError("Stripe Checkout session is missing order metadata")
            payment = db.session.scalar(
                select(Payment).where(Payment.checkout_session_id == session_id).with_for_update()
            )
            if payment is None or payment.provider != "stripe" or payment.checkout_session_id != session_id:
                raise ValueError("Checkout session does not match a Stripe payment")
            try:
                parsed_order_id = int(order_id)
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid order id") from exc
            order = db.session.scalar(select(Order).where(Order.id == parsed_order_id).with_for_update())
            if order is None or order.id != payment.order_id:
                raise ValueError("Checkout session order mismatch")
            if _value(metadata, "order_id") and str(_value(metadata, "order_id")) != str(order.id):
                raise ValueError("Checkout metadata order mismatch")

            succeeded = event_type in {"checkout.session.completed", "checkout.session.async_payment_succeeded"} \
                and _value(session, "payment_status") == "paid"
            if event_type == "checkout.session.async_payment_succeeded" and _value(session, "payment_status") != "paid":
                raise ValueError("Asynchronous success event is not marked paid")
            amount_total = _value(session, "amount_total")
            expected_amount = int(payment.amount * 100)
            currency = _value(session, "currency")
            if succeeded and (amount_total != expected_amount or currency != payment.currency.lower()):
                raise ValueError("Stripe payment amount or currency does not match order")

            if succeeded:
                payment_intent = _value(session, "payment_intent")
                if payment.status == "CAPTURED":
                    # The session can produce more than one success event.
                    pass
                elif payment.status == "REFUNDED":
                    pass
                elif order.status == "PENDING" and payment.status == "PENDING":
                    payment.status = "CAPTURED"
                    payment.provider_ref = payment_intent
                    order.status = "CONFIRMED"
                    order.version += 1
                    order.events.append(OrderEvent(
                        from_status="PENDING", to_status="CONFIRMED", actor="stripe-webhook",
                        note="Stripe payment confirmed", payload={"stripe_event_id": event_id},
                    ))
                    events.emit(
                        "order.created", "order", order.id, ordering_key=str(order.id),
                        order_id=order.id, order_number=order.order_number,
                        kitchen_id=order.kitchen_id, status=order.status, total=str(order.total),
                    )
                elif payment.status == "PENDING":
                    # A late success after local expiry/cancellation must never
                    # trigger fulfillment; refund it idempotently instead.
                    payment.status = "CAPTURED"
                    payment.provider_ref = payment_intent
                    db.session.flush()
                    payment.provider_ref = payment_service.refund(payment_intent, payment.amount)
                    payment.status = "REFUNDED"
                elif order.status != "PENDING":
                    payment.status = "CAPTURED"
                    payment.provider_ref = payment_intent
                    db.session.flush()
                    payment.provider_ref = payment_service.refund(payment_intent, payment.amount)
                    payment.status = "REFUNDED"
            elif event_type in {"checkout.session.async_payment_failed", "checkout.session.expired"}:
                if order.status == "PENDING" and payment.status == "PENDING":
                    order.status = "FAILED"
                    order.version += 1
                    order.cancelled_reason = "Payment failed or Checkout session expired"
                    payment.status = "FAILED"
                    payment.failure_reason = order.cancelled_reason
                    for item in order.items:
                        from sqlalchemy import func, update
                        db.session.execute(
                            update(MenuItem).where(MenuItem.id == item.menu_item_id, MenuItem.sold_today > 0)
                            .values(sold_today=func.greatest(MenuItem.sold_today - item.quantity, 0))
                        )
                    order.events.append(OrderEvent(
                        from_status="PENDING", to_status="FAILED", actor="stripe-webhook",
                        note=order.cancelled_reason, payload={"stripe_event_id": event_id},
                    ))
            elif event_type == "checkout.session.completed":
                # Delayed payment methods can complete the hosted session before
                # their asynchronous result arrives. Leave the hold in place.
                pass
        db.session.commit()
    except Exception:
        db.session.rollback()
        log.exception("Stripe webhook processing failed for event %s", event_id)
        return jsonify({"error": "Webhook processing failed"}), 500
    return jsonify({"received": True}), 200
