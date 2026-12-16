from flask import Blueprint, jsonify, request

from ...extensions import db
from ...services import auth as auth_service
from ...services.auth import AuthError
from ...services.order_service import OrderError  # noqa: F401  (kept for symmetry)

bp = Blueprint("auth", __name__, url_prefix="/auth")


def _err(e: AuthError):
    return jsonify({"error": {"code": e.code, "message": e.message}}), e.status_code


def _user_json(u):
    return {"id": u.id, "email": u.email, "role": u.role, "kitchen_id": u.kitchen_id}


@bp.post("/register")
def register():
    body = request.get_json(silent=True) or {}
    try:
        user, token = auth_service.register(body.get("email"), body.get("password"))
    except AuthError as e:
        return _err(e)
    return jsonify({"token": token, "user": _user_json(user)}), 201


@bp.post("/login")
def login():
    body = request.get_json(silent=True) or {}
    try:
        user, token = auth_service.login(body.get("email"), body.get("password"))
    except AuthError as e:
        return _err(e)
    return jsonify({"token": token, "user": _user_json(user)})


@bp.post("/logout")
def logout():
    auth_service.logout(auth_service.bearer_token())
    return jsonify({"ok": True})


@bp.get("/me")
def me():
    user = auth_service.resolve_token(auth_service.bearer_token())
    if user is None:
        return jsonify({"error": {"code": "UNAUTHORIZED", "message": "Not authenticated"}}), 401
    return jsonify({"user": _user_json(user)})
