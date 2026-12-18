import uuid
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ...extensions import db
from ...models import ItemOptionGroup, Kitchen, MenuCategory, MenuItem
from ...services import cache, rbac
from .serializers import item_json, kitchen_json

bp = Blueprint("menus", __name__, url_prefix="/menus")

ALLOWED_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024


@bp.get("/kitchens/<int:kitchen_id>")
def get_menu(kitchen_id):
    """Menu-only payload for a kitchen (lighter than the full kitchen resource)."""
    kitchen = db.session.scalar(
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
    if kitchen is None:
        return jsonify({"error": {"code": "KITCHEN_NOT_FOUND", "message": "Kitchen not found"}}), 404
    return jsonify(kitchen_json(kitchen, include_menu=True))


def _menu_item(kitchen_id: int, item_id: int) -> MenuItem | None:
    return db.session.scalar(
        select(MenuItem).where(MenuItem.id == item_id, MenuItem.kitchen_id == kitchen_id)
    )


def _upload_dir() -> Path:
    d = Path(current_app.static_folder) / "uploads" / "menu"
    d.mkdir(parents=True, exist_ok=True)
    return d


@bp.post("/kitchens/<int:kitchen_id>/items/<int:item_id>/image")
def upload_item_image(kitchen_id: int, item_id: int):
    """Owner/admin uploads a custom dish photo (multipart field: `file`).

    RBAC: kitchen_operator assigned to this kitchen, or admin.
    """
    denied = rbac.require_kitchen_access(kitchen_id)
    if denied is not None:
        return denied
    item = _menu_item(kitchen_id, item_id)
    if item is None:
        return jsonify({"error": {"code": "ITEM_NOT_FOUND", "message": "Menu item not found"}}), 404

    f = request.files.get("file")
    if f is None or not f.filename:
        return jsonify({"error": {"code": "VALIDATION", "message": "file is required"}}), 400
    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXT:
        return jsonify({"error": {"code": "VALIDATION",
                                  "message": f"image must be one of {sorted(ALLOWED_IMAGE_EXT)}"}}), 400
    data = f.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        return jsonify({"error": {"code": "VALIDATION", "message": "image exceeds 5 MB"}}), 413

    old_url = item.image_url
    fname = f"item{item_id}_{uuid.uuid4().hex[:12]}{ext}"
    (_upload_dir() / fname).write_bytes(data)
    item.image_url = f"/static/uploads/menu/{fname}"

    # best-effort cleanup of the previous custom upload
    if old_url and old_url.startswith("/static/uploads/"):
        try:
            (Path(current_app.static_folder).parent / old_url.lstrip("/")).unlink(missing_ok=True)
        except OSError:
            pass

    user = rbac.current_user()
    rbac.audit(user.email if user else "system", "menu_item.image.upload",
               "menu_item", item_id, {"kitchen_id": kitchen_id, "file": fname})
    db.session.commit()
    cache.cache_delete(f"kitchen:{kitchen_id}")
    return jsonify(item_json(item))


@bp.delete("/kitchens/<int:kitchen_id>/items/<int:item_id>/image")
def reset_item_image(kitchen_id: int, item_id: int):
    """Owner/admin removes the custom photo; the dish falls back to the
    keyword-matched SVG placeholder."""
    denied = rbac.require_kitchen_access(kitchen_id)
    if denied is not None:
        return denied
    item = _menu_item(kitchen_id, item_id)
    if item is None:
        return jsonify({"error": {"code": "ITEM_NOT_FOUND", "message": "Menu item not found"}}), 404

    old_url = item.image_url
    item.image_url = None
    if old_url and old_url.startswith("/static/uploads/"):
        try:
            (Path(current_app.static_folder).parent / old_url.lstrip("/")).unlink(missing_ok=True)
        except OSError:
            pass

    user = rbac.current_user()
    rbac.audit(user.email if user else "system", "menu_item.image.reset",
               "menu_item", item_id, {"kitchen_id": kitchen_id})
    db.session.commit()
    cache.cache_delete(f"kitchen:{kitchen_id}")
    return jsonify(item_json(item))
