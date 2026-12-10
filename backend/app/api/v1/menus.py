from flask import Blueprint, jsonify
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ...extensions import db
from ...models import ItemOptionGroup, Kitchen, MenuCategory, MenuItem
from .serializers import kitchen_json

bp = Blueprint("menus", __name__, url_prefix="/menus")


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
