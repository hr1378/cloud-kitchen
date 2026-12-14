"""Search + geospatial endpoints.

- /search: menu items + kitchens by text, dietary tags, price range, cuisine.
- /kitchens/near: haversine coverage check against kitchen lat/lng + service_radius_km.

ILIKE + JSONB containment keeps this portable; a dedicated search engine
(Typesense/Elastic) is the scale path — documented in README.
"""

import math

from flask import Blueprint, jsonify, request
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from ...extensions import db
from ...models import ItemOptionGroup, Kitchen, MenuItem
from ...services import cache
from .serializers import item_json, kitchen_json

bp = Blueprint("search", __name__, url_prefix="/search")

EARTH_RADIUS_KM = 6371.0


def _haversine_km(lat1, lng1, lat2, lng2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


@bp.get("")
def search():
    q = (request.args.get("q") or "").strip()
    diet = request.args.get("diet")           # e.g. vegetarian, vegan, gluten-free
    cuisine = request.args.get("cuisine")
    min_price = request.args.get("min_price", type=float)
    max_price = request.args.get("max_price", type=float)
    limit = min(int(request.args.get("limit", 20)), 100)
    offset = max(int(request.args.get("offset", 0)), 0)

    # Cache identical searches briefly — search is read-heavy and results
    # tolerate seconds of staleness (documented trade-off).
    ckey = f"search:{q}:{diet}:{cuisine}:{min_price}:{max_price}:{limit}:{offset}"

    def _run():
        # --- menu item hits ---
        item_q = (
            select(MenuItem)
            .options(selectinload(MenuItem.option_groups).selectinload(ItemOptionGroup.options))
            .where(MenuItem.is_available.is_(True))
        )
        if q:
            like = f"%{q}%"
            item_q = item_q.where(or_(
                MenuItem.name.ilike(like),
                MenuItem.description.ilike(like),
            ))
        if diet:
            item_q = item_q.where(MenuItem.dietary_tags.contains([diet.lower()]))
        if min_price is not None:
            item_q = item_q.where(MenuItem.price >= min_price)
        if max_price is not None:
            item_q = item_q.where(MenuItem.price <= max_price)

        items = list(db.session.scalars(item_q.limit(limit).offset(offset)))

        # --- kitchen hits (cuisine tags + name) ---
        kitchen_q = select(Kitchen).options(selectinload(Kitchen.brand)).where(Kitchen.is_open.is_(True))
        if q:
            like = f"%{q}%"
            kitchen_q = kitchen_q.where(or_(Kitchen.name.ilike(like), Kitchen.address.ilike(like)))
        if cuisine:
            kitchen_q = kitchen_q.where(Kitchen.cuisine_tags.contains([cuisine.lower()]))
        kitchens = list(db.session.scalars(kitchen_q.limit(limit).offset(offset)))

        return {
            "items": [{**item_json(i), "kitchen_id": i.kitchen_id} for i in items],
            "kitchens": [kitchen_json(k) for k in kitchens],
        }

    return jsonify(cache.cache_aside(ckey, _run, ttl=30))


@bp.get("/kitchens/near")
def kitchens_near():
    """GET params: lat, lng, radius_km — kitchens whose service area covers the point."""
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    radius = request.args.get("radius_km", type=float, default=10.0)
    if lat is None or lng is None:
        return jsonify({"error": {"code": "VALIDATION", "message": "lat and lng required"}}), 400

    # Pre-filter by bounding box for index-friendly scan, then exact haversine
    delta = radius / 111.0
    candidates = db.session.scalars(
        select(Kitchen)
        .options(selectinload(Kitchen.brand))
        .where(Kitchen.is_open.is_(True))
        .where(Kitchen.latitude.is_not(None))
        .where(Kitchen.latitude.between(lat - delta, lat + delta))
        .where(Kitchen.longitude.between(lng - delta / max(math.cos(math.radians(lat)), 0.01),
                                       lng + delta / max(math.cos(math.radians(lat)), 0.01)))
        .limit(200)
    )
    results = []
    for k in candidates:
        dist = _haversine_km(lat, lng, k.latitude, k.longitude)
        if dist <= max(radius, k.service_radius_km):
            results.append({**kitchen_json(k), "distance_km": round(dist, 2)})
    results.sort(key=lambda x: x["distance_km"])
    return jsonify({"kitchens": results})
