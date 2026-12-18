"""Admin/ops endpoints: dead-letter inspection & replay, consumer lag,
read-model stats. All administrative routes require an authenticated admin."""

from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from ...extensions import db
from ...services import rbac
from ...models import (
    ConsumerCursor, ConsumerFailure, DeadLetter, DeliveryPartner, Kitchen,
    KitchenOrderStats, Order, OrderItem, OutboxEvent, User,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.before_request
def _admin_only():
    """All /admin endpoints require the admin role."""
    user = rbac.current_user()
    if user is None:
        return jsonify({"error": {"code": "UNAUTHORIZED", "message": "Authentication required"}}), 401
    if user.role != "admin":
        return jsonify({"error": {"code": "FORBIDDEN", "message": "Admin role required"}}), 403
    return None


def _dlq_json(d: DeadLetter):
    return {
        "id": d.id,
        "consumer": d.consumer_name,
        "event_id": d.event_id,
        "event_type": d.event_type,
        "payload": d.payload,
        "error": d.error,
        "attempts": d.attempts,
        "failed_at": d.failed_at.isoformat() if d.failed_at else None,
        "replayed_at": d.replayed_at.isoformat() if d.replayed_at else None,
        "replay_count": d.replay_count,
    }


@bp.get("/events/dead-letters")
def list_dead_letters():
    q = select(DeadLetter).order_by(DeadLetter.id.desc())
    if request.args.get("pending") == "true":
        q = q.where(DeadLetter.replayed_at.is_(None))
    try:
        limit = min(max(int(request.args.get("limit", 50)), 1), 200)
    except ValueError:
        return jsonify({"error": {"code": "VALIDATION", "message": "limit must be an integer"}}), 400
    rows = db.session.scalars(q.limit(limit))
    return jsonify({"dead_letters": [_dlq_json(d) for d in rows]})


@bp.post("/events/dead-letters/<int:dlq_id>/replay")
def replay_dead_letter(dlq_id: int):
    """Requeue a poison message: clears inbox dedup for that consumer+event
    and schedules a fresh retry cycle."""
    from ...models import InboxEvent
    from ...workers.consumer import MAX_ATTEMPTS

    dl = db.session.get(DeadLetter, dlq_id)
    if dl is None:
        return jsonify({"error": {"code": "NOT_FOUND", "message": "Dead letter not found"}}), 404

    # allow the consumer to process this event again
    db.session.execute(
        InboxEvent.__table__.delete().where(
            InboxEvent.consumer_name == dl.consumer_name,
            InboxEvent.event_id == dl.event_id,
        )
    )
    existing_failure = db.session.scalar(
        select(ConsumerFailure).where(
            ConsumerFailure.consumer_name == dl.consumer_name,
            ConsumerFailure.event_id == dl.event_id,
        )
    )
    if existing_failure:
        db.session.delete(existing_failure)
    db.session.add(ConsumerFailure(
        consumer_name=dl.consumer_name,
        event_id=dl.event_id,
        payload=dl.payload,
        attempts=1,
        last_error=f"replay of DLQ #{dl.id}: {dl.error}",
        next_retry_at=datetime.now(timezone.utc),
    ))
    dl.replayed_at = datetime.now(timezone.utc)
    dl.replay_count += 1
    user = rbac.current_user()
    rbac.audit(user.email if user else "system", "dlq.replay", "dead_letter", dl.id,
               {"event_id": dl.event_id, "consumer": dl.consumer_name})
    db.session.commit()
    return jsonify({"ok": True, "replayed": _dlq_json(dl)})


@bp.get("/events/lag")
def consumer_lag():
    """Per-consumer lag: unpublished outbox count + cursor position."""
    unpublished = db.session.scalar(
        select(func.count(OutboxEvent.id)).where(OutboxEvent.published_at.is_(None))
    ) or 0
    max_outbox = db.session.scalar(select(func.max(OutboxEvent.id))) or 0
    cursors = db.session.scalars(select(ConsumerCursor)).all()
    return jsonify({
        "unpublished_outbox": unpublished,
        "max_outbox_id": max_outbox,
        "consumers": [
            {
                "name": c.consumer_name,
                "last_outbox_id": c.last_outbox_id,
                "lag": max_outbox - c.last_outbox_id,
            }
            for c in cursors
        ],
    })


# ---------- Management analytics ----------

@bp.get("/analytics")
def analytics():
    """Simple management dashboard: order/revenue totals, status mix,
    7-day revenue trend, top items, per-kitchen breakdown."""
    active_statuses = ("PENDING", "CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY")
    paid_statuses = ("CONFIRMED", "PREPARING", "READY", "OUT_FOR_DELIVERY", "DELIVERED")

    totals = db.session.execute(
        select(
            func.count(Order.id),
            func.coalesce(func.sum(Order.total).filter(Order.status.in_(paid_statuses)), 0),
            func.coalesce(func.sum(Order.total).filter(Order.status == "DELIVERED"), 0),
        )
    ).one()

    by_status = [
        {"status": s, "count": n}
        for s, n in db.session.execute(
            select(Order.status, func.count()).group_by(Order.status)
        ).all()
    ]

    # revenue per day, last 7 days (delivered orders only)
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    daily = {
        str(d): float(t) for d, t in db.session.execute(
            select(func.date(Order.created_at), func.coalesce(func.sum(Order.total), 0))
            .where(Order.status == "DELIVERED", Order.created_at >= week_ago)
            .group_by(func.date(Order.created_at))
        ).all()
    }
    revenue_7d = []
    for i in range(6, -1, -1):
        day = (datetime.now(timezone.utc) - timedelta(days=i)).date().isoformat()
        revenue_7d.append({"date": day, "revenue": round(daily.get(day, 0.0), 2)})

    top_items = [
        {"name": name, "quantity": int(qty), "revenue": str(round(float(rev), 2))}
        for name, qty, rev in db.session.execute(
            select(OrderItem.name, func.sum(OrderItem.quantity), func.sum(OrderItem.line_total))
            .group_by(OrderItem.name)
            .order_by(func.sum(OrderItem.quantity).desc())
            .limit(10)
        ).all()
    ]

    per_kitchen = [
        {
            "kitchen_id": kid, "name": name,
            "orders": int(cnt), "revenue": str(round(float(rev), 2)),
        }
        for kid, name, cnt, rev in db.session.execute(
            select(Order.kitchen_id, Kitchen.name, func.count(Order.id),
                   func.coalesce(func.sum(Order.total).filter(Order.status.in_(paid_statuses)), 0))
            .join(Kitchen, Kitchen.id == Order.kitchen_id)
            .group_by(Order.kitchen_id, Kitchen.name)
            .order_by(func.count(Order.id).desc())
        ).all()
    ]

    customers = db.session.scalar(
        select(func.count(func.distinct(Order.customer_ref)))
    ) or 0
    registered = db.session.scalar(
        select(func.count(func.distinct(Order.customer_ref))).where(Order.customer_ref.like("user:%"))
    ) or 0

    active_orders = db.session.scalar(
        select(func.count(Order.id)).where(Order.status.in_(active_statuses))
    ) or 0

    return jsonify({
        "totals": {
            "orders": int(totals[0] or 0),
            "revenue": str(round(float(totals[1] or 0), 2)),
            "delivered_revenue": str(round(float(totals[2] or 0), 2)),
            "active_orders": active_orders,
            "customers": int(customers),
            "registered_customers": int(registered),
        },
        "orders_by_status": by_status,
        "revenue_7d": revenue_7d,
        "top_items": top_items,
        "per_kitchen": per_kitchen,
    })


# ---------- Customers & order history ----------

@bp.get("/customers")
def list_customers():
    """Registered customers with their recent order history across kitchens.
    Owner view: one row per customer, orders newest-first."""
    users = db.session.scalars(
        select(User).where(User.role == "customer").order_by(User.email)
    ).all()
    out = []
    for u in users:
        orders = db.session.scalars(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.kitchen))
            .where(Order.customer_ref == f"user:{u.id}")
            .order_by(Order.created_at.desc())
            .limit(20)
        ).all()
        out.append({
            "id": u.id,
            "email": u.email,
            "orders": [
                {
                    "id": o.id,
                    "order_number": o.order_number,
                    "kitchen": o.kitchen.name if o.kitchen else None,
                    "status": o.status,
                    "total": str(o.total),
                    "version": o.version,
                    "created_at": o.created_at.isoformat() if o.created_at else None,
                    "items": [
                        {"name": i.name, "quantity": i.quantity}
                        for i in o.items
                    ],
                }
                for o in orders
            ],
        })
    return jsonify({"customers": out})


# ---------- User / role management ----------

@bp.get("/users")
def list_users():
    users = db.session.scalars(select(User).order_by(User.id)).all()
    return jsonify({"users": [
        {"id": u.id, "email": u.email, "role": u.role, "kitchen_id": u.kitchen_id,
         "created_at": u.created_at.isoformat() if u.created_at else None}
        for u in users
    ]})


@bp.post("/users/<int:user_id>/role")
def set_role(user_id: int):
    body = request.get_json(silent=True) or {}
    role = (body.get("role") or "").strip()
    if role not in rbac.ROLES:
        return jsonify({"error": {"code": "VALIDATION",
                                  "message": f"role must be one of {rbac.ROLES}"}}), 400
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({"error": {"code": "NOT_FOUND", "message": "User not found"}}), 404
    old = user.role
    user.role = role
    admin = rbac.current_user()
    rbac.audit(admin.email if admin else "system", "user.set_role", "user", user_id,
               {"from": old, "to": role})
    db.session.commit()
    return jsonify({"id": user_id, "role": role})


@bp.post("/users/<int:user_id>/kitchen")
def assign_kitchen(user_id: int):
    """Bind/unbind a kitchen_operator to a kitchen (owner assignment).
    Body: {"kitchen_id": 3} or {"kitchen_id": null} to unassign."""
    body = request.get_json(silent=True) or {}
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({"error": {"code": "NOT_FOUND", "message": "User not found"}}), 404
    kitchen_id = body.get("kitchen_id")
    if kitchen_id is not None:
        from ...models import Kitchen
        if db.session.get(Kitchen, int(kitchen_id)) is None:
            return jsonify({"error": {"code": "NOT_FOUND", "message": "Kitchen not found"}}), 404
        user.kitchen_id = int(kitchen_id)
    else:
        user.kitchen_id = None
    admin = rbac.current_user()
    rbac.audit(admin.email if admin else "system", "user.assign_kitchen", "user", user_id,
               {"kitchen_id": user.kitchen_id})
    db.session.commit()
    return jsonify({"id": user_id, "kitchen_id": user.kitchen_id})


@bp.get("/db-status")
def db_status():
    """Live DB connection info for the ops screen: server version, active
    connections, this session's client address."""
    from sqlalchemy import text
    version = db.session.scalar(text("SELECT version()"))
    active = db.session.scalar(text(
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND pid <> pg_backend_pid()"))
    client_addr = db.session.scalar(text("SELECT inet_client_addr()"))
    return jsonify({
        "connected": True,
        "version": (version or "").split(",")[0],
        "active_connections": int(active or 0),
        "client_addr": str(client_addr) if client_addr else None,
    })


# ---------- Delivery partners ----------

@bp.get("/partners")
def list_partners():
    partners = db.session.scalars(select(DeliveryPartner).order_by(DeliveryPartner.id)).all()
    return jsonify({"partners": [
        {"id": p.id, "user_id": p.user_id, "name": p.name, "phone": p.phone,
         "vehicle": p.vehicle, "is_active": p.is_active,
         "max_concurrent_deliveries": p.max_concurrent_deliveries}
        for p in partners
    ]})


@bp.post("/partners")
def create_partner():
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify({"error": {"code": "VALIDATION", "message": "name required"}}), 400
    user_id = body.get("user_id")
    partner_user = db.session.get(User, user_id) if user_id else None
    if user_id and (partner_user is None or partner_user.role not in ("customer", "delivery_partner")):
        return jsonify({"error": {"code": "VALIDATION", "message": "user_id must refer to an existing customer or delivery partner"}}), 400
    if partner_user and db.session.scalar(select(DeliveryPartner.id).where(DeliveryPartner.user_id == partner_user.id)):
        return jsonify({"error": {"code": "CONFLICT", "message": "User already has a delivery partner profile"}}), 409
    try:
        max_concurrent = int(body.get("max_concurrent_deliveries") or 3)
    except (TypeError, ValueError):
        return jsonify({"error": {"code": "VALIDATION", "message": "max_concurrent_deliveries must be a positive integer"}}), 400
    if not 1 <= max_concurrent <= 20:
        return jsonify({"error": {"code": "VALIDATION", "message": "max_concurrent_deliveries must be between 1 and 20"}}), 400
    partner = DeliveryPartner(
        name=name,
        phone=body.get("phone"),
        vehicle=body.get("vehicle"),
        user_id=partner_user.id if partner_user else None,
        max_concurrent_deliveries=max_concurrent,
    )
    if partner_user:
        partner_user.role = "delivery_partner"
    db.session.add(partner)
    admin = rbac.current_user()
    rbac.audit(admin.email if admin else "system", "partner.create", "delivery_partner",
               "new", {"name": name})
    db.session.commit()
    return jsonify({"id": partner.id, "name": partner.name}), 201


@bp.get("/kitchens/<int:kitchen_id>/stats")
def kitchen_stats(kitchen_id: int):
    """CQRS read model — served from kitchen_order_stats projection."""
    denied = rbac.require_kitchen_access(kitchen_id, roles=rbac.KITCHEN_STAFF_ROLES)
    if denied is not None:
        return denied
    row = db.session.get(KitchenOrderStats, kitchen_id)
    if row is None:
        return jsonify({
            "kitchen_id": kitchen_id, "total_orders": 0, "pending_count": 0,
            "active_count": 0, "delivered_count": 0, "cancelled_count": 0,
            "revenue_total": "0.00", "revenue_today": "0.00",
        })
    return jsonify({
        "kitchen_id": row.kitchen_id,
        "total_orders": row.total_orders,
        "pending_count": row.pending_count,
        "active_count": row.active_count,
        "delivered_count": row.delivered_count,
        "cancelled_count": row.cancelled_count,
        "revenue_total": str(row.revenue_total),
        "revenue_today": str(row.revenue_today),
        "last_event_at": row.last_event_at.isoformat() if row.last_event_at else None,
        "last_order_number": row.last_order_number,
    })
