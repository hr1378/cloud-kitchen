import logging
import hashlib
import json

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy.dialects.postgresql import insert as pg_insert

from ...extensions import db, get_redis
from ...models import IdempotencyKey, ItemOption, ItemOptionGroup, Kitchen, MenuItem, Order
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


def _cart_key(user_id: int) -> str:
    return f"cart:user:{user_id}"


def _customer_required():
    user = rbac.current_user()
    if user is None:
        return None, (jsonify({"error": {"code": "UNAUTHORIZED", "message": "Sign in to use your cart"}}), 401)
    if user.role != "customer":
        return None, (jsonify({"error": {"code": "FORBIDDEN", "message": "Customer account required"}}), 403)
    return user, None


@bp.get("/cart")
def get_cart():
    user, error = _customer_required()
    if error:
        return error
    try:
        redis = get_redis()
        key = _cart_key(user.id)
        raw = redis.get(key)
        if not raw:
            return jsonify({"kitchen_id": None, "items": []})
        cart = json.loads(raw)
        # Older builds copied the browser-wide cart into individual Redis
        # keys. Such entries have no trustworthy owner, so discard them once.
        if not isinstance(cart, dict) or cart.get("owner_user_id") != user.id:
            redis.delete(key)
            return jsonify({"kitchen_id": None, "items": []})
        return jsonify(cart)
    except Exception:
        log.exception("cart lookup failed")
        return jsonify({"error": {"code": "CART_UNAVAILABLE", "message": "Cart is temporarily unavailable"}}), 503


@bp.put("/cart")
def put_cart():
    user, error = _customer_required()
    if error:
        return error
    body = request.get_json(silent=True) or {}
    items = body.get("items")
    kitchen_id = body.get("kitchen_id")
    if not isinstance(items, list) or len(items) > 100:
        return jsonify({"error": {"code": "VALIDATION", "message": "items must be an array of at most 100 lines"}}), 400
    if items and (not isinstance(kitchen_id, int) or isinstance(kitchen_id, bool) or kitchen_id < 1):
        # Older browser carts may have item lines but no cached kitchen id.
        # Recover it from trusted menu records, and only accept one kitchen.
        try:
            item_ids = [int(item.get("menu_item_id")) for item in items if isinstance(item, dict)]
        except (TypeError, ValueError):
            item_ids = []
        if len(item_ids) != len(items) or not item_ids or any(item_id < 1 for item_id in item_ids):
            return jsonify({"error": {"code": "VALIDATION", "message": "Cart items need valid menu item ids"}}), 400
        kitchen_ids = {
            row[0] for row in db.session.query(MenuItem.kitchen_id)
            .filter(MenuItem.id.in_(item_ids)).distinct().all()
        }
        if len(kitchen_ids) != 1:
            return jsonify({"error": {"code": "VALIDATION", "message": "A cart must contain items from one restaurant"}}), 400
        kitchen_id = kitchen_ids.pop()
    if items and db.session.get(Kitchen, kitchen_id) is None:
        return jsonify({"error": {"code": "KITCHEN_NOT_FOUND", "message": "Kitchen not found"}}), 404
    clean = []
    for item in items:
        if not isinstance(item, dict):
            return jsonify({"error": {"code": "VALIDATION", "message": "Each cart item must be an object"}}), 400
        try:
            item_id = int(item.get("menu_item_id"))
            quantity = int(item.get("quantity"))
        except (TypeError, ValueError):
            return jsonify({"error": {"code": "VALIDATION", "message": "Each item needs a valid menu_item_id and quantity"}}), 400
        options = item.get("options") or []
        if item_id < 1 or quantity < 1 or quantity > 50 or not isinstance(options, list):
            return jsonify({"error": {"code": "VALIDATION", "message": "Invalid item quantity or options"}}), 400
        menu_item = db.session.get(MenuItem, item_id)
        if menu_item is None or menu_item.kitchen_id != kitchen_id or not menu_item.is_available:
            return jsonify({"error": {"code": "ITEM_UNAVAILABLE", "message": "An item is unavailable or belongs to another restaurant"}}), 409
        if not all(isinstance(opt, dict) for opt in options):
            return jsonify({"error": {"code": "VALIDATION", "message": "Invalid options"}}), 400
        for opt in options:
            try:
                group_id, option_id = int(opt.get("group_id")), int(opt.get("option_id"))
            except (TypeError, ValueError):
                return jsonify({"error": {"code": "VALIDATION", "message": "Invalid option selection"}}), 400
            option = db.session.get(ItemOption, option_id)
            group = db.session.get(ItemOptionGroup, group_id)
            if option is None or group is None or option.group_id != group.id or group.item_id != item_id or not option.is_available:
                return jsonify({"error": {"code": "BAD_OPTIONS", "message": "An option is invalid for this item"}}), 400
        clean.append({"menu_item_id": item_id, "quantity": quantity, "options": options,
                      "name": str(item.get("name", ""))[:160],
                      "unit_price": str(item.get("unit_price", "0"))[:24],
                      "options_label": str(item.get("options_label", ""))[:500]})
    cart = {"owner_user_id": user.id, "kitchen_id": kitchen_id if clean else None, "items": clean}
    try:
        redis = get_redis()
        if clean:
            redis.setex(_cart_key(user.id), 60 * 60 * 24 * 30, json.dumps(cart))
        else:
            redis.delete(_cart_key(user.id))
        return jsonify(cart)
    except Exception:
        log.exception("cart save failed")
        return jsonify({"error": {"code": "CART_UNAVAILABLE", "message": "Cart could not be saved"}}), 503


def _clear_server_cart(user_id: int):
    try:
        get_redis().delete(_cart_key(user_id))
    except Exception:
        log.exception("cart clear after checkout failed for user %s", user_id)


@bp.post("")
def checkout():
    """Checkout with Idempotency-Key support: a retried request with the same
    key returns the originally stored response instead of double-charging."""
    body = request.get_json(silent=True) or {}
    user, auth_error = _customer_required()
    if auth_error:
        return auth_error
    # Resolve an already-completed retry before requiring the mutable cart
    # (which is cleared after successful checkout).
    idem_key = request.headers.get("Idempotency-Key")
    if idem_key:
        digest = hashlib.sha256(f"user:{user.id}".encode()).hexdigest()[:24]
        saved_key = f"{digest}:{idem_key}"[:120]
        existing = db.session.get(IdempotencyKey, saved_key)
        if existing and existing.completed_at:
            _clear_server_cart(user.id)
            return existing.response_body, existing.response_status
        # Stripe session creation may have failed after the order was committed.
        # Reuse that pending order and Stripe's idempotency key on retry.
        if existing and existing.response_body and existing.response_body.get("pending_payment_order_id"):
            pending_id = existing.response_body["pending_payment_order_id"]
            pending_order = order_service.get_order(int(pending_id))
            if pending_order and pending_order.payment and pending_order.payment.status == "PENDING":
                try:
                    session = order_service.payments.create_checkout_session(
                        pending_order, f"checkout:{saved_key}"
                    )
                    response = {"order": order_json(pending_order, include_payment=True),
                                "checkout_url": session["url"]}
                    pending_order.payment.checkout_session_id = session["id"]
                    existing.response_status = 201
                    existing.response_body = response
                    existing.completed_at = pending_order.created_at
                    db.session.commit()
                    return response, 201
                except order_service.payments.PaymentError:
                    db.session.rollback()
                    return jsonify({"error": {"code": "PAYMENT_UNAVAILABLE", "message": "Could not start payment. Retry checkout."}}), 503
                if pending_order:
                    db.session.rollback()
                    return jsonify({"error": {"code": "CHECKOUT_EXPIRED", "message": "This checkout expired. Start a new checkout."}}), 409
            # A completed or terminal order must not be rebuilt from the cart
            # using the same idempotency key.
            if pending_order:
                db.session.rollback()
                return jsonify({"error": {"code": "CHECKOUT_EXPIRED", "message": "This checkout expired. Start a new checkout."}}), 409
    try:
        raw_cart = get_redis().get(_cart_key(user.id))
        server_cart = json.loads(raw_cart) if raw_cart else None
    except Exception:
        log.exception("checkout cart lookup failed")
        return jsonify({"error": {"code": "CART_UNAVAILABLE", "message": "Cart is temporarily unavailable"}}), 503
    if not server_cart or server_cart.get("owner_user_id") != user.id or not server_cart.get("items"):
        if server_cart and server_cart.get("owner_user_id") != user.id:
            _clear_server_cart(user.id)
        return jsonify({"error": {"code": "EMPTY_CART", "message": "Your cart is empty"}}), 409
    if not isinstance(server_cart.get("items"), list) or not isinstance(server_cart.get("kitchen_id"), int):
        _clear_server_cart(user.id)
        return jsonify({"error": {"code": "INVALID_CART", "message": "Saved cart is invalid; please add your items again"}}), 409
    body["kitchen_id"] = server_cart.get("kitchen_id")
    body["items"] = server_cart.get("items")

    scoped_idem_key = None
    if idem_key:
        identity = f"user:{user.id}"
        digest = hashlib.sha256(identity.encode()).hexdigest()[:24]
        scoped_idem_key = f"{digest}:{idem_key}"[:120]
        claim = db.session.execute(
            pg_insert(IdempotencyKey)
            .values(key=scoped_idem_key, endpoint="POST /orders")
            .on_conflict_do_nothing(index_elements=[IdempotencyKey.key])
        )
        if claim.rowcount == 0:
            existing = db.session.get(IdempotencyKey, scoped_idem_key)
            if existing and existing.completed_at:
                _clear_server_cart(user.id)
                return existing.response_body, existing.response_status
            if existing and existing.response_body and existing.response_body.get("pending_payment_order_id"):
                pending_order = order_service.get_order(int(existing.response_body["pending_payment_order_id"]))
                if pending_order and pending_order.payment and pending_order.payment.status == "PENDING":
                    try:
                        session = order_service.payments.create_checkout_session(
                            pending_order, f"checkout:{scoped_idem_key}"
                        )
                        pending_order.payment.checkout_session_id = session["id"]
                        response = {"order": order_json(pending_order, include_payment=True),
                                    "checkout_url": session["url"]}
                        existing.response_status = 201
                        existing.response_body = response
                        existing.completed_at = pending_order.created_at
                        db.session.commit()
                        return response, 201
                    except order_service.payments.PaymentError:
                        db.session.rollback()
                        return jsonify({"error": {"code": "PAYMENT_UNAVAILABLE", "message": "Could not start payment. Retry checkout."}}), 503
                if pending_order:
                    db.session.rollback()
                    return jsonify({"error": {"code": "CHECKOUT_EXPIRED", "message": "This checkout expired. Start a new checkout."}}), 409
            return jsonify({"error": {"code": "REQUEST_IN_FLIGHT", "message": "Duplicate request in progress"}}), 409
        # Keep the key claim while the order transaction is being assembled;
        # the winner stores the completed response in the same commit.
        db.session.flush()

    kitchen_id = body.get("kitchen_id")
    lines = body.get("items") or []
    address = body.get("delivery_address") or {}
    notes = body.get("delivery_notes")
    promo_code = body.get("promo_code")
    customer_ref = f"user:{user.id}"

    if not kitchen_id:
        db.session.rollback()
        return jsonify({"error": {"code": "VALIDATION", "message": "kitchen_id is required"}}), 400
    if not address.get("line1"):
        db.session.rollback()
        return jsonify({"error": {"code": "VALIDATION", "message": "delivery_address.line1 is required"}}), 400

    try:
        order = order_service.create_order(
            kitchen_id=int(kitchen_id), customer_ref=customer_ref,
            lines=lines, delivery_address=address, delivery_notes=notes,
            promo_code=promo_code,
            idempotency_record=db.session.get(IdempotencyKey, scoped_idem_key) if scoped_idem_key else None,
        )
    except OrderError as e:
        db.session.rollback()
        return _error(e)
    except Exception:
        db.session.rollback()
        log.exception("checkout failed")
        return jsonify({"error": {"code": "INTERNAL", "message": "Checkout failed"}}), 500

    if not current_app.config.get("PAYMENTS_MOCK", True):
        try:
            session = order_service.payments.create_checkout_session(
                order, f"checkout:{scoped_idem_key or f'user:{user.id}:order:{order.id}'}"
            )
            order.payment.checkout_session_id = session["id"]
            resp_body = {"order": order_json(order, include_payment=True),
                         "checkout_url": session["url"]}
        except order_service.payments.PaymentError:
            db.session.rollback()
            log.exception("Stripe Checkout session creation failed for order %s", order.id)
            return jsonify({"error": {"code": "PAYMENT_UNAVAILABLE", "message": "Could not start payment. Retry checkout."}}), 503
    else:
        resp_body = order_json(order, include_payment=True)
    status = 201
    if scoped_idem_key:
        try:
            idem_record = db.session.get(IdempotencyKey, scoped_idem_key)
            idem_record.response_status = status
            idem_record.response_body = resp_body
            idem_record.completed_at = order.created_at
            db.session.commit()
        except Exception:
            db.session.rollback()
            log.exception("checkout idempotency completion failed")
            return jsonify({"error": {"code": "INTERNAL", "message": "Checkout completion failed"}}), 500
    else:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            log.exception("checkout completion failed")
            return jsonify({"error": {"code": "INTERNAL", "message": "Checkout completion failed"}}), 500
    if current_app.config.get("PAYMENTS_MOCK", True):
        _clear_server_cart(user.id)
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
        "discount_amount": str(priced["discount_amount"]),
        "promo_code": priced["promo_code"],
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
    user = rbac.current_user()
    ref = _customer_ref()
    if not ref:
        return jsonify({"error": {"code": "VALIDATION", "message": "customer_ref required"}}), 400
    if user is not None and user.role == "customer":
        ref = f"user:{user.id}"
    elif user is not None and user.role not in ("admin",) + rbac.KITCHEN_STAFF_ROLES:
        return jsonify({"error": {"code": "FORBIDDEN", "message": "Not authorized"}}), 403
    try:
        limit = min(max(int(request.args.get("limit", 20)), 1), 100)
        offset = max(int(request.args.get("offset", 0)), 0)
    except ValueError:
        return jsonify({"error": {"code": "VALIDATION", "message": "limit and offset must be integers"}}), 400
    orders = order_service.list_orders_for_customer(ref, limit, offset)
    if user and user.role in rbac.KITCHEN_STAFF_ROLES:
        orders = [o for o in orders if rbac.user_manages_kitchen(user, o.kitchen_id)]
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
