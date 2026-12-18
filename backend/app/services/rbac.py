"""RBAC decorators + object-level authorization helpers."""

import functools

from flask import g, jsonify, request
from sqlalchemy import select

from ..extensions import db
from ..models import Order, User
from . import auth as auth_service

ROLES = ("customer", "kitchen_operator", "chef", "delivery_partner", "admin")

# Roles that work inside a kitchen's staff surfaces (queue, transitions).
# kitchen_operator = owner/manager (also manages menu + photos);
# chef = line staff (queue only, no menu/photo management).
KITCHEN_STAFF_ROLES = ("kitchen_operator", "chef")


def current_user() -> User | None:
    if "user" not in g:
        g.user = auth_service.resolve_token(auth_service.bearer_token())
    return g.user


def require_auth(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        user = current_user()
        if user is None:
            return jsonify({"error": {"code": "UNAUTHORIZED", "message": "Authentication required"}}), 401
        return fn(*a, **kw)
    return wrapper


def require_role(*roles: str):
    def deco(fn):
        @functools.wraps(fn)
        @require_auth
        def wrapper(*a, **kw):
            user = current_user()
            if user.role not in roles:
                return jsonify({"error": {"code": "FORBIDDEN", "message": "Insufficient role"}}), 403
            return fn(*a, **kw)
        return wrapper
    return deco


def user_manages_kitchen(user: User | None, kitchen_id: int) -> bool:
    """Object-level authz: admins manage everything; kitchen staff
    (operators + chefs) only the kitchen they are assigned to
    (users.kitchen_id)."""
    if user is None:
        return False
    if user.role == "admin":
        return True
    if user.role not in KITCHEN_STAFF_ROLES:
        return False
    return user.kitchen_id == kitchen_id


def require_kitchen_access(kitchen_id: int, roles=("kitchen_operator",)):
    """Kitchen staff may only touch their assigned kitchen's resources;
    admin may touch all. `roles` selects which staff roles are allowed
    (default: owner/manager only — chefs are excluded from menu/photo
    management). Returns error response or None."""
    user = current_user()
    if user is None:
        return jsonify({"error": {"code": "UNAUTHORIZED", "message": "Authentication required"}}), 401
    if user.role == "admin":
        return None
    if user.role not in roles:
        return jsonify({"error": {"code": "FORBIDDEN", "message": "Kitchen role required"}}), 403
    if not user_manages_kitchen(user, kitchen_id):
        return jsonify({"error": {"code": "FORBIDDEN",
                                  "message": "Not assigned to this kitchen"}}), 403
    return None


def order_belongs_to_customer(order: Order) -> bool:
    """Object-level authz: customers may only read/cancel their own orders.
    Staff roles bypass."""
    user = current_user()
    if user is None:
        return False
    if user.role == "admin":
        return True
    if user.role in KITCHEN_STAFF_ROLES:
        return user_manages_kitchen(user, order.kitchen_id)
    if user.role == "delivery_partner":
        from ..models import Delivery, DeliveryPartner
        partner = db.session.scalar(
            select(DeliveryPartner).where(DeliveryPartner.user_id == user.id)
        )
        if partner is None:
            return False
        return db.session.scalar(
            select(Delivery.id).where(
                Delivery.order_id == order.id, Delivery.partner_id == partner.id
            )
        ) is not None
    return order.customer_ref == f"user:{user.id}"


def audit(actor: str, action: str, entity_type: str, entity_id, payload: dict | None = None):
    from ..models import AdminAuditLog
    db.session.add(AdminAuditLog(
        actor=actor, action=action, entity_type=entity_type,
        entity_id=str(entity_id), payload=payload or {},
        ip=request.remote_addr,
    ))
