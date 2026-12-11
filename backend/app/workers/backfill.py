"""Rebuild the kitchen_order_stats read model from the orders table.

This is the 'event replay / rebuild derived read models' procedure: truncate
the projection and recompute from source-of-truth order data.
Run: python -m app.workers.backfill
"""

import logging

from sqlalchemy import func, select

from .. import create_app
from ..extensions import db
from ..models import KitchenOrderStats, Order
from .handlers import ACTIVE_STATUSES

log = logging.getLogger("backfill")


def rebuild(app):
    with app.app_context():
        db.session.query(KitchenOrderStats).delete()

        rows = db.session.execute(
            select(
                Order.kitchen_id,
                func.count(Order.id),
                func.count(Order.id).filter(Order.status == "PENDING"),
                func.count(Order.id).filter(Order.status.in_(ACTIVE_STATUSES)),
                func.count(Order.id).filter(Order.status == "DELIVERED"),
                func.count(Order.id).filter(Order.status == "CANCELLED"),
                func.coalesce(func.sum(Order.total).filter(Order.status == "DELIVERED"), 0),
            ).group_by(Order.kitchen_id)
        ).all()

        for kitchen_id, total, pending, active, delivered, cancelled, revenue in rows:
            db.session.add(KitchenOrderStats(
                kitchen_id=kitchen_id,
                total_orders=total,
                pending_count=pending,
                active_count=active,
                delivered_count=delivered,
                cancelled_count=cancelled,
                revenue_total=revenue,
                revenue_today=0,  # daily revenue is event-driven; not backfilled
            ))
        db.session.commit()
        log.info("rebuilt stats for %d kitchens", len(rows))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    rebuild(create_app())
