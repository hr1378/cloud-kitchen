"""Delivery partner + dispatch endpoints."""

from flask import Blueprint, jsonify, request

from ...extensions import db
from ...models import Delivery, DeliveryPartner, Order
from ...services import delivery as delivery_service, rbac
from ...services.delivery import DeliveryError
from ...services.order_service import OrderError, get_order
from sqlalchemy import select
from sqlalchemy.orm import selectinload

bp = Blueprint("delivery", __name__, url_prefix="/delivery")


def _err(e):
    return jsonify({"error": {"code": e.code, "message": e.message}}), e.status_code


def _delivery_json(d: Delivery):
    o = d.order
    return {
        "id": d.id,
        "order_id": d.order_id,
        "order_number": o.order_number if o else None,
        "status": d.status,
        "partner_id": d.partner_id,
        "version": d.version,
        "pickup": {"lat": d.pickup_lat, "lng": d.pickup_lng,
                   "address": o.kitchen.address if o and o.kitchen else None},
        "dropoff": {"lat": d.dropoff_lat, "lng": d.dropoff_lng,
                    "address": o.delivery_address if o else None},
        "items": [
            {"name": i.name, "quantity": i.quantity}
            for i in (o.items if o else [])
        ],
        "assigned_at": d.assigned_at.isoformat() if d.assigned_at else None,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


# ---------- Partner self-service ----------

@bp.get("/partners/me/deliveries")
@rbac.require_role("delivery_partner", "admin")
def my_deliveries():
    user = rbac.current_user()
    partner = db.session.scalar(select(DeliveryPartner).where(DeliveryPartner.user_id == user.id))
    if partner is None:
        return jsonify({"error": {"code": "NO_PARTNER_PROFILE", "message": "No partner profile"}}), 404
    if user.role == "delivery_partner" and not partner.is_active:
        return jsonify({"error": {"code": "ACCOUNT_DISABLED", "message": "Partner account is inactive"}}), 403
    deliveries = delivery_service.list_partner_deliveries(
        partner.id, active_only=request.args.get("active", "true") != "false")
    return jsonify({"deliveries": [_delivery_json(d) for d in deliveries]})


@bp.post("/deliveries/<int:delivery_id>/claim")
@rbac.require_role("delivery_partner", "admin")
def claim(delivery_id):
    user = rbac.current_user()
    partner = db.session.scalar(select(DeliveryPartner).where(DeliveryPartner.user_id == user.id))
    if partner is None:
        return jsonify({"error": {"code": "NO_PARTNER_PROFILE", "message": "No partner profile"}}), 404
    if not partner.is_active:
        return jsonify({"error": {"code": "ACCOUNT_DISABLED", "message": "Partner account is inactive"}}), 403
    try:
        d = delivery_service.claim_delivery(delivery_id, partner)
    except DeliveryError as e:
        return _err(e)
    return jsonify(_delivery_json(d))


@bp.post("/deliveries/<int:delivery_id>/transition")
@rbac.require_role("delivery_partner", "admin")
def partner_transition(delivery_id):
    user = rbac.current_user()
    body = request.get_json(silent=True) or {}
    to_status = (body.get("to_status") or "").upper()
    partner = db.session.scalar(select(DeliveryPartner).where(DeliveryPartner.user_id == user.id))
    partner_id = partner.id if partner else None
    # admin may act on any delivery; partners only their own
    if user.role == "delivery_partner" and partner is None:
        return jsonify({"error": {"code": "NO_PARTNER_PROFILE", "message": "No partner profile"}}), 404
    if user.role == "delivery_partner" and (partner is None or not partner.is_active):
        return jsonify({"error": {"code": "ACCOUNT_DISABLED", "message": "Partner account is inactive"}}), 403
    try:
        d = delivery_service.transition_delivery(
            delivery_id, to_status,
            partner_id=partner_id if user.role == "delivery_partner" else None,
            actor=f"{user.role}:{user.email}",
        )
    except DeliveryError as e:
        return _err(e)
    return jsonify(_delivery_json(d))


# ---------- Dispatch (kitchen ops / admin) ----------

@bp.get("/unassigned")
@rbac.require_role("kitchen_operator", "delivery_partner", "admin")
def unassigned():
    user = rbac.current_user()
    if user.role == "kitchen_operator" and user.kitchen_id is None:
        return jsonify({"deliveries": []})
    deliveries = delivery_service.list_unassigned()
    if user.role == "kitchen_operator":
        deliveries = [d for d in deliveries if d.order and d.order.kitchen_id == user.kitchen_id]
    elif user.role == "delivery_partner":
        partner = db.session.scalar(select(DeliveryPartner).where(DeliveryPartner.user_id == user.id))
        if partner is None or not partner.is_active:
            return jsonify({"deliveries": []})
    return jsonify({"deliveries": [_delivery_json(d) for d in deliveries]})


@bp.post("/deliveries/<int:delivery_id>/assign")
@rbac.require_role("kitchen_operator", "admin")
def assign(delivery_id):
    body = request.get_json(silent=True) or {}
    partner_id = body.get("partner_id")
    if not partner_id:
        return jsonify({"error": {"code": "VALIDATION", "message": "partner_id required"}}), 400
    user = rbac.current_user()
    if user.role == "kitchen_operator":
        if user.kitchen_id is None:
            return jsonify({"error": {"code": "FORBIDDEN", "message": "Kitchen assignment required"}}), 403
        delivery = db.session.get(Delivery, delivery_id)
        if delivery is None:
            return jsonify({"error": {"code": "NOT_FOUND", "message": "Delivery not found"}}), 404
        order = db.session.get(Order, delivery.order_id)
        if order is None or not rbac.user_manages_kitchen(user, order.kitchen_id):
            return jsonify({"error": {"code": "FORBIDDEN", "message": "Not assigned to this kitchen"}}), 403
    try:
        partner_id = int(partner_id)
    except (TypeError, ValueError):
        return jsonify({"error": {"code": "VALIDATION", "message": "partner_id must be an integer"}}), 400
    try:
        d = delivery_service.assign_delivery(
            delivery_id, partner_id, actor=f"{user.role}:{user.email}")
    except DeliveryError as e:
        return _err(e)
    rbac.audit(user.email, "delivery.assign", "delivery", delivery_id, {"partner_id": partner_id})
    db.session.commit()
    return jsonify(_delivery_json(d))
