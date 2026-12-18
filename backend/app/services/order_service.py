"""Order aggregate: pricing, checkout, and the lifecycle state machine.

Business rules enforced here:
- Prices are recomputed server-side at checkout; client-supplied prices are ignored.
- Option selections are validated against the item's option groups.
- Status transitions are only allowed via ORDER_TRANSITIONS.
- Every transition writes an append-only OrderEvent and bumps `version`
  (optimistic concurrency — callers must pass the version they saw).
- Cancellation after CONFIRMED triggers a mock refund and restocks items.
"""

import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from flask import current_app
from sqlalchemy import func, select, update
from sqlalchemy.orm import selectinload

from ..extensions import db
from ..models import (
    Delivery, ItemOptionGroup, Kitchen, MenuItem, Order, OrderEvent, OrderItem,
    Payment, Promotion, ORDER_TRANSITIONS, TERMINAL_STATUSES,
)
from . import events
from . import payments

log = logging.getLogger(__name__)


class OrderError(Exception):
    """Domain error with an HTTP-friendly code."""
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _utcnow():
    return datetime.now(timezone.utc)


def _order_number() -> str:
    return f"CK-{secrets.token_hex(4).upper()}"


# ---------- Pricing ----------

def find_promotion(code: str) -> Promotion | None:
    return db.session.scalar(
        select(Promotion).where(Promotion.code == code.strip().upper())
    )


def _promo_discount(promo: Promotion, subtotal: Decimal) -> Decimal:
    """Validate promo against subtotal/window/usage; return discount amount."""
    now = _utcnow()
    if not promo.is_active:
        raise OrderError("PROMO_INACTIVE", "Promotion is not active", 422)
    if promo.starts_at and promo.starts_at > now:
        raise OrderError("PROMO_NOT_STARTED", "Promotion has not started yet", 422)
    if promo.ends_at and promo.ends_at < now:
        raise OrderError("PROMO_EXPIRED", "Promotion has expired", 422)
    if promo.max_uses is not None and promo.used_count >= promo.max_uses:
        raise OrderError("PROMO_EXHAUSTED", "Promotion usage limit reached", 422)
    if subtotal < promo.min_subtotal:
        raise OrderError(
            "PROMO_MIN_SUBTOTAL",
            f"Promotion requires subtotal >= {promo.min_subtotal}",
            422,
        )
    if promo.percent_off is not None:
        discount = (subtotal * promo.percent_off / Decimal("100")).quantize(Decimal("0.01"))
    else:
        discount = promo.fixed_amount
    if promo.max_discount is not None:
        discount = min(discount, promo.max_discount)
    return min(discount, subtotal)  # never discount below zero


def price_cart(kitchen: Kitchen, lines: list[dict], promo_code: str | None = None) -> dict:
    """Validate cart lines against live menu data and compute totals.

    Each line: {"menu_item_id": int, "quantity": int,
                "options": [{"group_id": int, "option_id": int}], "notes": str?}
    Returns priced breakdown; raises OrderError on invalid input.
    """
    if not lines:
        raise OrderError("EMPTY_CART", "Cart is empty")
    if len(lines) > 100:
        raise OrderError("CART_TOO_LARGE", "Too many line items")

    item_ids = [l["menu_item_id"] for l in lines]
    items = {
        i.id: i for i in db.session.scalars(
            select(MenuItem)
            .options(selectinload(MenuItem.option_groups).selectinload(ItemOptionGroup.options))
            .where(MenuItem.id.in_(item_ids), MenuItem.kitchen_id == kitchen.id)
        )
    }

    subtotal = Decimal("0.00")
    priced_lines = []

    for line in lines:
        try:
            qty = int(line.get("quantity"))
        except (TypeError, ValueError, AttributeError):
            raise OrderError("BAD_QUANTITY", "Quantity must be a whole number")
        if qty < 1 or qty > 50:
            raise OrderError("BAD_QUANTITY", "Quantity must be between 1 and 50")
        item = items.get(line["menu_item_id"])
        if item is None:
            raise OrderError("ITEM_NOT_FOUND", f"Menu item {line['menu_item_id']} not found in this kitchen", 404)
        if not item.is_available:
            raise OrderError("ITEM_UNAVAILABLE", f"'{item.name}' is currently unavailable", 409)
        if item.daily_stock_limit is not None and item.sold_today + qty > item.daily_stock_limit:
            raise OrderError("OUT_OF_STOCK", f"'{item.name}' is out of stock for today", 409)

        unit_price = item.price
        chosen: list[dict] = []
        selected_option_ids = set()

        for group in item.option_groups:
            group_picks = [o for o in (line.get("options") or []) if o.get("group_id") == group.id]
            n = len(group_picks)
            if n < group.min_select or n > group.max_select:
                raise OrderError(
                    "BAD_OPTIONS",
                    f"'{item.name}' / '{group.name}': select between {group.min_select} and {group.max_select}",
                )
            for pick in group_picks:
                opt = next((o for o in group.options if o.id == pick["option_id"]), None)
                if opt is None or not opt.is_available:
                    raise OrderError("BAD_OPTIONS", f"Invalid option {pick.get('option_id')} for '{group.name}'")
                if opt.id in selected_option_ids:
                    raise OrderError("BAD_OPTIONS", "Duplicate option selected")
                selected_option_ids.add(opt.id)
                unit_price += opt.price_delta
                chosen.append({
                    "group": group.name,
                    "group_id": group.id,
                    "option_id": opt.id,
                    "name": opt.name,
                    "price_delta": str(opt.price_delta),
                })

        # Options belonging to groups not on this item are rejected
        known_group_ids = {g.id for g in item.option_groups}
        for o in line.get("options") or []:
            if o.get("group_id") not in known_group_ids:
                raise OrderError("BAD_OPTIONS", "Option does not belong to this item")

        if unit_price < 0:
            raise OrderError("BAD_OPTIONS", f"Options for '{item.name}' reduce the price below zero")

        line_total = (unit_price * qty).quantize(Decimal("0.01"))
        subtotal += line_total
        priced_lines.append({
            "menu_item_id": item.id,
            "name": item.name,
            "quantity": qty,
            "unit_price": unit_price,
            "options": chosen,
            "line_total": line_total,
            "notes": (line.get("notes") or "")[:500] or None,
            "prep_time_minutes": item.prep_time_minutes,
        })

    subtotal = subtotal.quantize(Decimal("0.01"))
    delivery_fee = kitchen.delivery_fee.quantize(Decimal("0.01"))
    # MVP: flat tax rate from config; replace with per-jurisdiction engine later.
    tax_rate = Decimal(current_app.config.get("TAX_RATE", "0.08"))

    discount = Decimal("0.00")
    promo = None
    if promo_code:
        promo = find_promotion(promo_code)
        if promo is None:
            raise OrderError("PROMO_NOT_FOUND", "Invalid promotion code", 422)
        discount = _promo_discount(promo, subtotal)

    # Tax applies to the discounted merchandise subtotal (delivery untaxed in MVP)
    taxable = max(subtotal - discount, Decimal("0.00"))
    tax_amount = (taxable * tax_rate).quantize(Decimal("0.01"))
    total = subtotal - discount + delivery_fee + tax_amount

    if subtotal < kitchen.min_order_amount:
        raise OrderError(
            "BELOW_MIN_ORDER",
            f"Minimum order is {kitchen.min_order_amount}; your subtotal is {subtotal}",
            422,
        )

    return {
        "lines": priced_lines,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "discount_amount": discount,
        "promo_code": promo.code if promo else None,
        "tax_amount": tax_amount,
        "total": total,
        "currency": "USD",
    }


# ---------- Checkout ----------

def create_order(kitchen_id: int, customer_ref: str, lines: list[dict],
                 delivery_address: dict, delivery_notes: str | None = None,
                 promo_code: str | None = None, idempotency_record=None) -> Order:
    if not current_app.config.get("PAYMENTS_MOCK", True) and (
        not current_app.config.get("STRIPE_SECRET_KEY")
        or not current_app.config.get("STRIPE_WEBHOOK_SECRET")
        or not current_app.config.get("STRIPE_SUCCESS_URL")
        or not current_app.config.get("STRIPE_CANCEL_URL")
    ):
        raise OrderError(
            "PAYMENT_UNAVAILABLE",
            "Stripe payments are not configured; please try again later",
            503,
        )

    kitchen = db.session.get(Kitchen, kitchen_id)
    if kitchen is None:
        raise OrderError("KITCHEN_NOT_FOUND", "Kitchen not found", 404)
    if not kitchen.is_open:
        raise OrderError("KITCHEN_CLOSED", "This kitchen is currently closed", 409)

    # Capacity check: count active orders vs kitchen capacity
    active = db.session.scalar(
        select(func.count(Order.id)).where(
            Order.kitchen_id == kitchen.id,
            Order.status.in_(["PENDING", "CONFIRMED", "PREPARING", "READY"]),
        )
    ) or 0
    if active >= kitchen.max_concurrent_orders:
        raise OrderError("KITCHEN_AT_CAPACITY", "Kitchen is at capacity right now; try again shortly", 503)

    priced = price_cart(kitchen, lines, promo_code)

    order = Order(
        order_number=_order_number(),
        kitchen_id=kitchen.id,
        customer_ref=customer_ref,
        status="PENDING",
        delivery_address=delivery_address,
        delivery_notes=delivery_notes,
        subtotal=priced["subtotal"],
        delivery_fee=priced["delivery_fee"],
        tax_amount=priced["tax_amount"],
        discount_amount=priced["discount_amount"],
        total=priced["total"],
        currency=priced["currency"],
        estimated_ready_at=_utcnow() + timedelta(minutes=kitchen.avg_prep_minutes),
    )

    for pl in priced["lines"]:
        order.items.append(OrderItem(
            menu_item_id=pl["menu_item_id"],
            name=pl["name"],
            quantity=pl["quantity"],
            unit_price=pl["unit_price"],
            options=pl["options"],
            line_total=pl["line_total"],
            notes=pl["notes"],
        ))

    db.session.add(order)
    db.session.flush()  # assign order.id

    # Reserve stock (optimistic; oversell prevented by check constraint-free approach:
    # sold_today updated atomically with a guarded UPDATE below)
    for pl in priced["lines"]:
        res = db.session.execute(
            update(MenuItem)
            .where(
                MenuItem.id == pl["menu_item_id"],
                MenuItem.is_available.is_(True),
                (MenuItem.daily_stock_limit.is_(None))
                | (MenuItem.sold_today + pl["quantity"] <= MenuItem.daily_stock_limit),
            )
            .values(sold_today=MenuItem.sold_today + pl["quantity"])
        )
        if res.rowcount == 0:
            db.session.rollback()
            raise OrderError("OUT_OF_STOCK", f"'{pl['name']}' just sold out", 409)

    # Consume one promo use — guarded UPDATE prevents overshoot of max_uses
    if priced.get("promo_code"):
        promo = find_promotion(priced["promo_code"])
        res = db.session.execute(
            update(Promotion)
            .where(Promotion.id == promo.id)
            .where((Promotion.max_uses.is_(None)) | (Promotion.used_count < Promotion.max_uses))
            .values(used_count=Promotion.used_count + 1)
        )
        if res.rowcount == 0:
            db.session.rollback()
            raise OrderError("PROMO_EXHAUSTED", "Promotion usage limit reached", 422)

    # Mock payments capture synchronously; Stripe orders remain pending until
    # a signed webhook confirms successful payment.
    try:
        if current_app.config.get("PAYMENTS_MOCK", True):
            ref = payments.charge(order.total, order.currency, order.order_number)
            payment = Payment(order_id=order.id, amount=order.total, currency=order.currency,
                              status="CAPTURED", provider="mock", provider_ref=ref)
        else:
            payment = Payment(order_id=order.id, amount=order.total, currency=order.currency,
                              status="PENDING", provider="stripe")
        db.session.add(payment)
    except payments.PaymentError as e:
        order.status = "FAILED"
        db.session.add(_make_event(order, None, "FAILED", "system", str(e)))
        db.session.commit()
        raise OrderError("PAYMENT_FAILED", "Payment failed", 402)

    _record_event(order, None, "PENDING", "system", "order created")
    if current_app.config.get("PAYMENTS_MOCK", True):
        events.emit(
            "order.created", "order", order.id, ordering_key=str(order.id),
            order_id=order.id, order_number=order.order_number,
            kitchen_id=kitchen.id, status=order.status, total=str(order.total),
        )
    if idempotency_record is not None:
        idempotency_record.response_body = {"pending_payment_order_id": order.id}
    db.session.commit()

    return order


# ---------- State machine ----------

def _make_event(order: Order, from_status, to_status, actor, note=None, payload=None):
    return OrderEvent(
        order_id=order.id, from_status=from_status, to_status=to_status,
        actor=actor, note=note, payload=payload or {},
    )


def _record_event(order: Order, from_status, to_status, actor, note=None, payload=None):
    db.session.add(_make_event(order, from_status, to_status, actor, note, payload))


def transition_order(order_id: int, to_status: str, actor: str,
                     expected_version: int | None = None,
                     note: str | None = None,
                     payload: dict | None = None) -> Order:
    """Move an order through the lifecycle. Enforces transitions + optimistic locking."""
    order = db.session.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.payment))
        .where(Order.id == order_id)
        .with_for_update()
    )
    if order is None:
        raise OrderError("ORDER_NOT_FOUND", "Order not found", 404)

    if expected_version is not None and order.version != expected_version:
        raise OrderError(
            "VERSION_CONFLICT",
            f"Order was modified (version {order.version}); reload and retry",
            409,
        )

    if order.status in TERMINAL_STATUSES:
        raise OrderError("INVALID_TRANSITION", f"Order is already {order.status}", 409)

    allowed = ORDER_TRANSITIONS.get(order.status, set())
    if to_status not in allowed:
        raise OrderError(
            "INVALID_TRANSITION",
            f"Cannot move order from {order.status} to {to_status}",
            409,
        )

    from_status = order.status
    order.status = to_status
    order.version += 1
    order.updated_at = _utcnow()

    if to_status == "CANCELLED":
        order.cancelled_reason = note
        _handle_cancellation(order)
    elif to_status == "FAILED" and order.payment and order.payment.status == "PENDING":
        order.payment.status = "FAILED"
        order.payment.failure_reason = note or "Payment session expired"
        for item in order.items:
            db.session.execute(
                update(MenuItem)
                .where(MenuItem.id == item.menu_item_id, MenuItem.sold_today > 0)
                .values(sold_today=func.greatest(MenuItem.sold_today - item.quantity, 0))
            )
        if order.payment.provider == "stripe" and order.payment.checkout_session_id:
            try:
                from .payments import expire_checkout_session
                expire_checkout_session(order.payment.checkout_session_id)
            except payments.PaymentError:
                log.exception("could not expire Stripe Checkout for order %s", order.order_number)

    if to_status == "READY" and from_status != "READY":
        # Same-transaction side effect: order READY => delivery enters dispatch.
        # The kitchen-stats consumer calls the same idempotent function as a
        # backstop if this path ever changes.
        from . import delivery as delivery_service
        delivery_service.create_delivery_for_order(order)

    _record_event(order, from_status, to_status, actor, note=note, payload=payload)
    events.emit(
        "order.status_changed", "order", order.id, ordering_key=str(order.id),
        order_id=order.id, order_number=order.order_number,
        kitchen_id=order.kitchen_id, from_status=from_status, to_status=to_status,
        version=order.version, actor=actor,
    )
    db.session.commit()
    return order


def _cancel_open_deliveries(order: Order):
    """Cancelling an order must also cancel its in-flight delivery, or the
    courier keeps driving food for a dead order."""
    d = db.session.scalar(
        select(Delivery)
        .where(Delivery.order_id == order.id,
               Delivery.status.in_(("UNASSIGNED", "ASSIGNED", "PICKED_UP")))
        .with_for_update()
    )
    if d is None:
        return
    frm = d.status
    d.status = "CANCELLED"
    d.version += 1
    events.emit(
        "delivery.status_changed", "delivery", d.id, ordering_key=str(d.order_id),
        delivery_id=d.id, order_id=d.order_id, partner_id=d.partner_id,
        from_status=frm, to_status="CANCELLED",
    )


def _handle_cancellation(order: Order):
    """Refund captured payment, cancel any open delivery, restock items."""
    _cancel_open_deliveries(order)
    if order.payment and order.payment.status == "PENDING" and order.payment.provider == "stripe" and order.payment.checkout_session_id:
        try:
            payments.expire_checkout_session(order.payment.checkout_session_id)
        except payments.PaymentError:
            log.exception("could not expire Stripe Checkout for order %s", order.order_number)
    if order.payment and order.payment.status == "CAPTURED" and order.payment.provider_ref:
        try:
            refund_ref = payments.refund(order.payment.provider_ref, order.payment.amount)
            order.payment.status = "REFUNDED"
            order.payment.provider_ref = refund_ref
        except Exception:
            log.exception("refund failed for order %s", order.order_number)
    elif order.payment and order.payment.status == "PENDING":
        order.payment.status = "FAILED"
        order.payment.failure_reason = order.cancelled_reason or "Order cancelled before payment"

    # Restock: decrement sold_today for each item (guarded at 0)
    for item in order.items:
        db.session.execute(
            update(MenuItem)
            .where(MenuItem.id == item.menu_item_id, MenuItem.sold_today > 0)
            .values(sold_today=func.greatest(MenuItem.sold_today - item.quantity, 0))
        )


def get_order(order_id: int) -> Order | None:
    return db.session.scalar(
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.events),
            selectinload(Order.payment),
            selectinload(Order.kitchen),
        )
        .where(Order.id == order_id)
    )


def list_orders_for_customer(customer_ref: str, limit: int = 20, offset: int = 0) -> list[Order]:
    return list(db.session.scalars(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.customer_ref == customer_ref)
        .order_by(Order.created_at.desc())
        .limit(limit).offset(offset)
    ))


def list_kitchen_queue(kitchen_id: int, statuses: list[str] | None = None) -> list[Order]:
    q = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.payment))
        .where(Order.kitchen_id == kitchen_id)
        .order_by(Order.created_at.asc())
    )
    if statuses:
        q = q.where(Order.status.in_(statuses))
    else:
        q = q.where(Order.status.notin_(list(TERMINAL_STATUSES)))
    return list(db.session.scalars(q))
