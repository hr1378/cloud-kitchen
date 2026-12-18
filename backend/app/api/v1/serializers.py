"""Response serializers — keep API contracts in one place."""

from decimal import Decimal

from ...services import food_images


def _dec(v):
    return str(v) if isinstance(v, Decimal) else v


def brand_json(b):
    return {"id": b.id, "name": b.name, "slug": b.slug, "is_active": b.is_active}


def kitchen_json(k, include_menu=False):
    data = {
        "id": k.id,
        "brand": brand_json(k.brand) if k.brand else None,
        "name": k.name,
        "slug": k.slug,
        "address": k.address,
        "latitude": k.latitude,
        "longitude": k.longitude,
        "is_open": k.is_open,
        "avg_prep_minutes": k.avg_prep_minutes,
        "delivery_fee": _dec(k.delivery_fee),
        "min_order_amount": _dec(k.min_order_amount),
    }
    if include_menu:
        data["categories"] = [category_json(c) for c in sorted(k.categories, key=lambda c: c.sort_order)]
    return data


def category_json(c):
    return {
        "id": c.id,
        "name": c.name,
        "sort_order": c.sort_order,
        "items": [item_json(i) for i in c.items if i.is_available],
    }


def item_json(i):
    return {
        "id": i.id,
        "name": i.name,
        "description": i.description,
        "price": _dec(i.price),
        "image_url": i.image_url or food_images.image_for(i.name),
        "prep_time_minutes": i.prep_time_minutes,
        "is_available": i.is_available,
        "option_groups": [
            {
                "id": g.id,
                "name": g.name,
                "min_select": g.min_select,
                "max_select": g.max_select,
                "options": [
                    {
                        "id": o.id,
                        "name": o.name,
                        "price_delta": _dec(o.price_delta),
                    }
                    for o in g.options if o.is_available
                ],
            }
            for g in i.option_groups
        ],
    }


def order_item_json(i):
    return {
        "id": i.id,
        "menu_item_id": i.menu_item_id,
        "name": i.name,
        "quantity": i.quantity,
        "unit_price": _dec(i.unit_price),
        "options": i.options,
        "line_total": _dec(i.line_total),
        "notes": i.notes,
    }


def order_event_json(e):
    return {
        "id": e.id,
        "from_status": e.from_status,
        "to_status": e.to_status,
        "actor": e.actor,
        "note": e.note,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


def order_json(o, include_events=False, include_payment=False):
    data = {
        "id": o.id,
        "order_number": o.order_number,
        "kitchen_id": o.kitchen_id,
        "kitchen_name": o.kitchen.name if o.kitchen else None,
        "customer_ref": o.customer_ref,
        "status": o.status,
        "version": o.version,
        "delivery_address": o.delivery_address,
        "delivery_notes": o.delivery_notes,
        "subtotal": _dec(o.subtotal),
        "delivery_fee": _dec(o.delivery_fee),
        "tax_amount": _dec(o.tax_amount),
        "discount_amount": _dec(o.discount_amount),
        "total": _dec(o.total),
        "currency": o.currency,
        "estimated_ready_at": o.estimated_ready_at.isoformat() if o.estimated_ready_at else None,
        "cancelled_reason": o.cancelled_reason,
        "created_at": o.created_at.isoformat() if o.created_at else None,
        "updated_at": o.updated_at.isoformat() if o.updated_at else None,
        "items": [order_item_json(i) for i in o.items],
    }
    if include_events:
        data["events"] = [order_event_json(e) for e in o.events]
    if include_payment and o.payment:
        data["payment"] = {
            "status": o.payment.status,
            "provider": o.payment.provider,
            "amount": _dec(o.payment.amount),
        }
    return data
