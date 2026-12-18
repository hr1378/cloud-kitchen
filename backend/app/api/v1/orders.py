import logging

from flask import Blueprint, jsonify, request

from ...extensions import db
from ...models import IdempotencyKey, Order
from ...services import auth as auth_service
from ...services import order_service, rbac
from ...services.order_service import OrderError
from .serializers import order_json

log = logging.getLogger(__name__)
bp = Blueprint("orders", __name__, url_prefix="/orders")


def _error(e: OrderError):
    return jsonify({"error": {"code": e.code, "message": e.message}}), e.status_code


def _customer_ref():
    """Resolve the customer identity for this request.

    Authenticated users -> `user:<id>`; guests fall back to the
    `X-Customer-Ref` header / `customer_ref` query param (anonymous UUID).
    """
    user = auth_service.resolve_token(auth_service.bearer_token())
    if user is not None:
        return f"user:{user.id}"
    ref = request.headers.get("X-Customer-Ref") or request.args.get("customer_ref")
    if not ref:
        return None
    return ref[:80]


@bp.post("")
def checkout():
    """Checkout with Idempotency-Key support: a retried request with the same
    key returns the originally stored response instead of double-charging."""
    idem_key = request.headers.get("Idempotency-Key")
    body = request.get_json(silent=True) or {}

    if idem_key:
        existing = db.session.get(IdempotencyKey, idem_key[:120])
        if existing and existing.completed_at:
            return existing.response_body, existing.response_status
        if existing and not existing.completed_at:
            # in-flight duplicate — tell client to back off
            return jsonify({"error": {"code": "REQUEST_IN_FLIGHT", "message": "Duplicate request in progress"}}), 409

    kitchen_id = body.get("kitchen_id")
    lines = body.get("items") or []
    address = body.get("delivery_address") or {}
    notes = body.get("delivery_notes")
    promo_code = body.get("promo_code")
    customer_ref = _customer_ref() or body.get("customer_ref") or "anonymous"

    if not kitchen_id:
        return jsonify({"error": {"code": "VALIDATION", "message": "kitchen_id is required"}}), 400
    if not address.get("line1"):
        return jsonify({"error": {"code": "VALIDATION", "message": "delivery_address.line1 is required"}}), 400

    try:
        order = order_service.create_order(
            kitchen_id=int(kitchen_id), customer_ref=customer_ref,
            lines=lines, delivery_address=address, delivery_notes=notes,
            promo_code=promo_code,
        )
    except OrderError as e:
        return _error(e)
    except Exception:
        log.exception("checkout failed")
        return jsonify({"error": {"code": "INTERNAL", "message": "Checkout failed"}}), 500

    resp_body = order_json(order, include_payment=True)
    status = 201
    if idem_key:
        db.session.add(IdempotencyKey(
            key=idem_key[:120], endpoint="POST /orders",
            response_status=status, response_body=resp_body,
            completed_at=order.created_at,
        ))
        db.session.commit()
    return resp_body, status


@bp.post("/quote")
def quote():
    """Price a cart without creating an order (checkout preview)."""
    body = request.get_json(silent=True) or {}
    kitchen_id = body.get("kitchen_id")
    if not kitchen_id:
        return jsonify({"error": {"code": "VALIDATION", "message": "kitchen_id is required"}}), 400
    try:
        from ...models import Kitchen
        kitchen = db.session.get(Kitchen, int(kitchen_id))
        if kitchen is None:
            raise OrderError("KITCHEN_NOT_FOUND", "Kitchen not found", 404)
        priced = order_service.price_cart(kitchen, body.get("items") or [], body.get("promo_code"))
    except OrderError as e:
        return _error(e)
    return jsonify({
        "subtotal": str(priced["subtotal"]),
        "delivery_fee": str(priced["delivery_fee"]),
        "tax_amount": str(priced["tax_amount"]),
        "total": str(priced["total"]),
        "currency": priced["currency"],
    })


def _staff_outside_kitchen(order):
    """Kitchen staff may only read/cancel orders of their assigned kitchen
    (admins bypass). Returns a 404 response or None — mirrors the
    ORDER_NOT_FOUND convention so cross-kitchen orders aren't revealed."""
    user = rbac.current_user()
    if (user is not None and user.role in rbac.KITCHEN_STAFF_ROLES
            and not rbac.user_manages_kitchen(user, order.kitchen_id)):
        return jsonify({"error": {"code": "ORDER_NOT_FOUND", "message": "Order not found"}}), 404
    return None


@bp.get("/<int:order_id>")
def get_order(order_id):
    order = order_service.get_order(order_id)
    if order is None:
        return jsonify({"error": {"code": "ORDER_NOT_FOUND", "message": "Order not found"}}), 404
    if not rbac.order_belongs_to_customer(order):
        # IDOR protection: don't reveal existence to unauthorized users
        return jsonify({"error": {"code": "ORDER_NOT_FOUND", "message": "Order not found"}}), 404
    denied = _staff_outside_kitchen(order)
    if denied is not None:
        return denied
    return jsonify(order_json(order, include_events=True, include_payment=True))


@bp.get("")
def list_orders():
    ref = _customer_ref()
    if not ref:
        return jsonify({"error": {"code": "VALIDATION", "message": "customer_ref required"}}), 400
    limit = min(int(request.args.get("limit", 20)), 100)
    offset = max(int(request.args.get("offset", 0)), 0)
    orders = order_service.list_orders_for_customer(ref, limit, offset)
    return jsonify({"orders": [order_json(o) for o in orders]})


@bp.post("/<int:order_id>/cancel")
def cancel_order(order_id):
    body = request.get_json(silent=True) or {}
    order = order_service.get_order(order_id)
    if order is None or not rbac.order_belongs_to_customer(order):
        return jsonify({"error": {"code": "ORDER_NOT_FOUND", "message": "Order not found"}}), 404
    denied = _staff_outside_kitchen(order)
    if denied is not None:
        return denied
    user = rbac.current_user()
    try:
        order = order_service.transition_order(
            order_id,
            "CANCELLED",
            actor=user.email if user else "customer",
            expected_version=body.get("version"),
            note=body.get("reason"),
        )
    except OrderError as e:
        return _error(e)
    return jsonify(order_json(order, include_payment=True))


@bp.post("/<int:order_id>/transition")
def transition(order_id):
    """Generic transition endpoint (kitchen ops / partner / admin).

    Body: {"to_status": "PREPARING", "version": 3, "note": "...", "actor": "kitchen:12"}
    """
    body = request.get_json(silent=True) or {}
    to_status = (body.get("to_status") or "").upper()
    user = rbac.current_user()
    if user is None or user.role not in ("admin",) + rbac.KITCHEN_STAFF_ROLES:
        return jsonify({"error": {"code": "FORBIDDEN", "message": "Kitchen/admin role required"}}), 403
    if user.role in rbac.KITCHEN_STAFF_ROLES:
        existing = order_service.get_order(order_id)
        if existing is None:
            return jsonify({"error": {"code": "ORDER_NOT_FOUND", "message": "Order not found"}}), 404
        if not rbac.user_manages_kitchen(user, existing.kitchen_id):
            return jsonify({"error": {"code": "FORBIDDEN",
                                      "message": "Not assigned to this kitchen"}}), 403
    actor = f"{user.role}:{user.email}"
    if not to_status:
        return jsonify({"error": {"code": "VALIDATION", "message": "to_status required"}}), 400
    try:
        order = order_service.transition_order(
            order_id, to_status, actor=actor,
            expected_version=body.get("version"),
            note=body.get("note"), payload=body.get("payload"),
        )
    except OrderError as e:
        return _error(e)
    return jsonify(order_json(order, include_events=True, include_payment=True))


# ---------- Kitchen queue ----------

@bp.get("/kitchen/<int:kitchen_id>/queue")
def kitchen_queue(kitchen_id):
    user = rbac.current_user()
    if user is None or user.role not in ("admin",) + rbac.KITCHEN_STAFF_ROLES:
        return jsonify({"error": {"code": "FORBIDDEN", "message": "Kitchen/admin role required"}}), 403
    if user.role in rbac.KITCHEN_STAFF_ROLES:
        denied = rbac.require_kitchen_access(kitchen_id, roles=rbac.KITCHEN_STAFF_ROLES)
        if denied is not None:
            return denied
    statuses = request.args.get("status")
    status_list = [s.strip().upper() for s in statuses.split(",")] if statuses else None
    orders = order_service.list_kitchen_queue(kitchen_id, status_list)
    return jsonify({"orders": [order_json(o, include_payment=True) for o in orders]})
