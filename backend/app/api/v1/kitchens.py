from flask import Blueprint, jsonify, request
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ...extensions import db
from ...models import ItemOptionGroup, Kitchen, MenuCategory, MenuItem
from ...services import cache
from ...services import rbac
from .serializers import kitchen_json

bp = Blueprint("kitchens", __name__, url_prefix="/kitchens")


@bp.get("")
def list_kitchens():
    """List open kitchens, optionally filtered by brand slug or name search."""
    q = (
        select(Kitchen)
        .options(selectinload(Kitchen.brand))
        .where(Kitchen.is_open.is_(True))
        .order_by(Kitchen.name)
    )
    brand = request.args.get("brand")
    if brand:
        q = q.join(Kitchen.brand).where(Kitchen.brand.has(slug=brand))
    search = request.args.get("q")
    if search:
        q = q.where(Kitchen.name.ilike(f"%{search}%"))

    limit = min(int(request.args.get("limit", 50)), 200)
    offset = max(int(request.args.get("offset", 0)), 0)

    # Cache-aside: catalog reads are hot + read-heavy; price/stock are NOT
    # served from here (checkout always reprices live from Postgres).
    key = f"kitchens:{brand or ''}:{search or ''}:{limit}:{offset}"
    payload = cache.cache_aside(key, lambda: {
        "kitchens": [
            kitchen_json(k)
            for k in db.session.scalars(q.limit(limit).offset(offset))
        ]
    }, ttl=60)
    return jsonify(payload)


def _load_kitchen(kitchen_id):
    return db.session.scalar(
        select(Kitchen)
        .options(
            selectinload(Kitchen.brand),
            selectinload(Kitchen.categories)
            .selectinload(MenuCategory.items)
            .selectinload(MenuItem.option_groups)
            .selectinload(ItemOptionGroup.options),
        )
        .where(Kitchen.id == kitchen_id)
    )


@bp.get("/<int:kitchen_id>")
def get_kitchen(kitchen_id):
    payload = cache.cache_aside(f"kitchen:{kitchen_id}", lambda: (
        kitchen_json(k, include_menu=True) if (k := _load_kitchen(kitchen_id)) else None
    ), ttl=120)
    if payload is None:
        return jsonify({"error": {"code": "KITCHEN_NOT_FOUND", "message": "Kitchen not found"}}), 404
    return jsonify(payload)


@bp.get("/<int:kitchen_id>/dashboard")
def kitchen_dashboard(kitchen_id):
    """API composition: kitchen profile + CQRS read-model stats in one call,
    avoiding chatty fan-out from the client."""
    denied = rbac.require_kitchen_access(kitchen_id, roles=rbac.KITCHEN_STAFF_ROLES)
    if denied is not None:
        return denied
    kitchen = db.session.scalar(
        select(Kitchen).options(selectinload(Kitchen.brand)).where(Kitchen.id == kitchen_id)
    )
    if kitchen is None:
        return jsonify({"error": {"code": "KITCHEN_NOT_FOUND", "message": "Kitchen not found"}}), 404
    from ...models import KitchenOrderStats
    stats = db.session.get(KitchenOrderStats, kitchen_id)
    return jsonify({
        "kitchen": kitchen_json(kitchen),
        "stats": {
            "total_orders": stats.total_orders if stats else 0,
            "pending_count": stats.pending_count if stats else 0,
            "active_count": stats.active_count if stats else 0,
            "delivered_count": stats.delivered_count if stats else 0,
            "cancelled_count": stats.cancelled_count if stats else 0,
            "revenue_total": str(stats.revenue_total) if stats else "0.00",
            "revenue_today": str(stats.revenue_today) if stats else "0.00",
        },
    })


@bp.get("/<int:kitchen_id>/capacity")
def kitchen_capacity(kitchen_id):
    """Live capacity for checkout pre-flight."""
    from ...models import Order
    from sqlalchemy import func
    kitchen = db.session.get(Kitchen, kitchen_id)
    if kitchen is None:
        return jsonify({"error": {"code": "KITCHEN_NOT_FOUND", "message": "Kitchen not found"}}), 404
    active = db.session.scalar(
        select(func.count(Order.id)).where(
            Order.kitchen_id == kitchen.id,
            Order.status.in_(["PENDING", "CONFIRMED", "PREPARING", "READY"]),
        )
    ) or 0
    return jsonify({
        "kitchen_id": kitchen.id,
        "active_orders": active,
        "max_concurrent_orders": kitchen.max_concurrent_orders,
        "available": active < kitchen.max_concurrent_orders and kitchen.is_open,
    })
