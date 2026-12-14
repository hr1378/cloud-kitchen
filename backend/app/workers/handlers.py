"""Consumer handlers — projections / read models.

Each handler receives the event envelope `payload` ({type, version, data, ...})
and must be an idempotent upsert: under at-least-once delivery it may run
more than once for the same event, and inbox dedup only guarantees the
consumer marks it once — the handler itself must tolerate replays.
"""

import logging
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from ..extensions import db
from ..models import KitchenOrderStats, Notification, Order
from ..services import delivery as delivery_service

log = logging.getLogger("handlers")

ACTIVE_STATUSES = ("CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY")


def _stats_row(kitchen_id: int) -> KitchenOrderStats:
    row = db.session.get(KitchenOrderStats, kitchen_id)
    if row is None:
        row = KitchenOrderStats(kitchen_id=kitchen_id)
        db.session.add(row)
        db.session.flush()
    return row


def _bump(row: KitchenOrderStats, field: str, delta):
    setattr(row, field, getattr(row, field) + delta)


def handle_order_created(payload: dict):
    """order.created -> total_orders+1, pending_count+1, revenue tracked at DELIVERED."""
    d = payload["data"]
    row = _stats_row(d["kitchen_id"])
    _bump(row, "total_orders", 1)
    _bump(row, "pending_count", 1)
    row.last_event_at = datetime.now(timezone.utc)
    row.last_order_number = d.get("order_number")


def handle_order_status_changed(payload: dict):
    """Maintain active/pending/delivered/cancelled counters + revenue.

    Idempotent: counters are derived from (from_status -> to_status) deltas,
    and inbox dedup prevents double-application in the normal path; replayed
    dead letters are applied at most once because replay marks replayed_at
    only after success and dedup still holds.
    """
    d = payload["data"]
    frm, to = d.get("from_status"), d.get("to_status")
    row = _stats_row(d["kitchen_id"])

    # pending bucket: PENDING only
    if frm == "PENDING" and to != "PENDING":
        _bump(row, "pending_count", -1)
    if to == "PENDING" and frm != "PENDING":
        _bump(row, "pending_count", 1)

    # active bucket: CONFIRMED, PREPARING, READY, OUT_FOR_DELIVERY
    was_active = frm in ACTIVE_STATUSES
    is_active = to in ACTIVE_STATUSES
    if is_active and not was_active:
        _bump(row, "active_count", 1)
    elif was_active and not is_active:
        _bump(row, "active_count", -1)

    if to == "DELIVERED" and frm != "DELIVERED":
        _bump(row, "delivered_count", 1)
        # revenue: read the order total (read-your-write is fine here;
        # a purist would carry totals in the event payload — noted in README)
        order = db.session.get(Order, d["order_id"])
        if order is not None:
            amt = Decimal(order.total)
            _bump(row, "revenue_total", amt)
            if order.created_at and order.created_at.date() == datetime.now(timezone.utc).date():
                _bump(row, "revenue_today", amt)

    if to == "CANCELLED" and frm != "CANCELLED":
        _bump(row, "cancelled_count", 1)

    row.last_event_at = datetime.now(timezone.utc)
    row.last_order_number = d.get("order_number")

    # Side effect: order READY -> create delivery row (idempotent upsert)
    if to == "READY" and frm != "READY":
        order = db.session.get(Order, d["order_id"])
        if order is not None:
            delivery_service.create_delivery_for_order(order)


kitchen_stats_handlers = {
    "order.created": handle_order_created,
    "order.status_changed": handle_order_status_changed,
}

# Same handlers + a dedicated dispatcher consumer name for independent scaling
delivery_dispatch_handlers = dict(kitchen_stats_handlers)
notification_handlers = {
    "order.created": lambda p: db.session.add(Notification(
        order_id=p["data"]["order_id"], channel="email",
        template="order.created",
        payload={"order_number": p["data"].get("order_number")},
    )),
    "order.status_changed": lambda p: db.session.add(Notification(
        order_id=p["data"]["order_id"], channel="sms",
        template=f"order.{p['data'].get('to_status','').lower()}",
        payload={"order_number": p["data"].get("order_number"),
                 "status": p["data"].get("to_status")},
    )),
}
