"""Delivery aggregate: assignment, partner claim (race-safe), status flow.

Claim safety: SELECT ... FOR UPDATE on the delivery row serializes concurrent
claims; the second claimant sees partner_id already set and gets CONFLICT.
Delivery status changes emit domain events like orders do.
"""

import logging
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from ..extensions import db
from ..models import Delivery, DeliveryPartner, Order, OrderItem
from . import events

log = logging.getLogger(__name__)

DELIVERY_TRANSITIONS = {
    "UNASSIGNED": {"ASSIGNED", "CANCELLED"},
    "ASSIGNED": {"PICKED_UP", "CANCELLED", "UNASSIGNED"},  # UNASSIGNED = reassignment
    "PICKED_UP": {"DELIVERED", "CANCELLED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}


class DeliveryError(Exception):
    def __init__(self, code, message, status_code=400):
        super().__init__(message)
        self.code, self.message, self.status_code = code, message, status_code


def _utcnow():
    return datetime.now(timezone.utc)


def create_delivery_for_order(order: Order) -> Delivery:
    """Called when an order becomes READY (by dispatcher consumer or directly)."""
    existing = db.session.scalar(select(Delivery).where(Delivery.order_id == order.id))
    if existing:
        return existing
    kitchen = order.kitchen
    d = Delivery(
        order_id=order.id,
        pickup_lat=kitchen.latitude if kitchen else None,
        pickup_lng=kitchen.longitude if kitchen else None,
        dropoff_lat=(order.delivery_address or {}).get("lat"),
        dropoff_lng=(order.delivery_address or {}).get("lng"),
    )
    db.session.add(d)
    db.session.flush()
    events.emit(
        "delivery.created", "delivery", d.id, ordering_key=str(order.id),
        delivery_id=d.id, order_id=order.id, kitchen_id=order.kitchen_id,
    )
    return d


def assign_delivery(delivery_id: int, partner_id: int, actor: str) -> Delivery:
    d = db.session.scalar(
        select(Delivery).where(Delivery.id == delivery_id).with_for_update()
    )
    if d is None:
        raise DeliveryError("NOT_FOUND", "Delivery not found", 404)
    if d.status != "UNASSIGNED":
        raise DeliveryError("INVALID_STATE", f"Delivery is {d.status}, not UNASSIGNED", 409)
    partner = db.session.get(DeliveryPartner, partner_id)
    if partner is None or not partner.is_active:
        raise DeliveryError("PARTNER_NOT_FOUND", "Partner not found or inactive", 404)
    try:
        # Serialize assignments to a partner so concurrent requests cannot
        # exceed their active-delivery limit.
        db.session.scalar(select(DeliveryPartner.id).where(
            DeliveryPartner.id == partner_id
        ).with_for_update())
        active = db.session.scalar(
            select(func.count(Delivery.id)).where(
                Delivery.partner_id == partner_id,
                Delivery.status.in_(["ASSIGNED", "PICKED_UP"]),
            )
        ) or 0
        if active >= partner.max_concurrent_deliveries:
            raise DeliveryError("PARTNER_AT_CAPACITY", "Partner at capacity", 409)

        d.partner_id = partner_id
        d.status = "ASSIGNED"
        d.assigned_at = _utcnow()
        d.version += 1
        events.emit(
            "delivery.status_changed", "delivery", d.id, ordering_key=str(d.order_id),
            delivery_id=d.id, order_id=d.order_id, partner_id=partner_id,
            from_status="UNASSIGNED", to_status="ASSIGNED",
        )
        db.session.commit()
        return d
    except Exception:
        db.session.rollback()
        raise


def transition_delivery(delivery_id: int, to_status: str, partner_id: int | None = None,
                        actor: str = "system") -> Delivery:
    """Partner-driven transitions. PICKED_UP/DELIVERED require ownership
    (partner_id) unless actor is admin/system."""
    d = db.session.scalar(
        select(Delivery)
        .options(selectinload(Delivery.order))
        .where(Delivery.id == delivery_id)
        .with_for_update()
    )
    if d is None:
        raise DeliveryError("NOT_FOUND", "Delivery not found", 404)
    if partner_id is not None and d.partner_id != partner_id:
        raise DeliveryError("NOT_OWNER", "Delivery is assigned to another partner", 403)
    allowed = DELIVERY_TRANSITIONS.get(d.status, set())
    if to_status not in allowed:
        raise DeliveryError("INVALID_TRANSITION", f"Cannot move delivery {d.status} -> {to_status}", 409)

    frm = d.status
    d.status = to_status
    d.version += 1
    now = _utcnow()
    if to_status == "PICKED_UP":
        d.picked_up_at = now
    elif to_status == "DELIVERED":
        d.delivered_at = now
    elif to_status == "UNASSIGNED":  # reassignment
        d.partner_id = None
        d.assigned_at = None

    # Keep the order aggregate in step with courier progress. Order transitions
    # commit the shared session, so the delivery row update above is persisted
    # with them — same pattern as the previous DELIVERED-only sync.
    if d.order is not None and to_status in ("PICKED_UP", "DELIVERED"):
        from . import order_service
        if to_status == "PICKED_UP" and d.order.status == "READY":
            order_service.transition_order(
                d.order.id, "OUT_FOR_DELIVERY", actor=actor,
                note="picked up by courier",
            )
        elif to_status == "DELIVERED":
            if d.order.status == "READY":
                order_service.transition_order(
                    d.order.id, "OUT_FOR_DELIVERY", actor=actor,
                    note="delivery completed",
                )
            if d.order.status == "OUT_FOR_DELIVERY":
                order_service.transition_order(
                    d.order.id, "DELIVERED", actor=actor,
                    note="delivery completed",
                )

    events.emit(
        "delivery.status_changed", "delivery", d.id, ordering_key=str(d.order_id),
        delivery_id=d.id, order_id=d.order_id, partner_id=d.partner_id,
        from_status=frm, to_status=to_status,
    )
    db.session.commit()
    return d


def claim_delivery(delivery_id: int, partner: DeliveryPartner) -> Delivery:
    """Partner self-claim of an UNASSIGNED delivery — race-safe via row lock."""
    return assign_delivery(delivery_id, partner.id, actor=f"partner:{partner.id}")


def list_partner_deliveries(partner_id: int, active_only: bool = True) -> list[Delivery]:
    q = (
        select(Delivery)
        .options(selectinload(Delivery.order).selectinload(Order.items))
        .where(Delivery.partner_id == partner_id)
        .order_by(Delivery.created_at.desc())
    )
    if active_only:
        q = q.where(Delivery.status.in_(["ASSIGNED", "PICKED_UP"]))
    return list(db.session.scalars(q.limit(50)))


def list_unassigned() -> list[Delivery]:
    return list(db.session.scalars(
        select(Delivery)
        .options(selectinload(Delivery.order))
        .where(Delivery.status == "UNASSIGNED")
        .order_by(Delivery.created_at.asc())
        .limit(100)
    ))
