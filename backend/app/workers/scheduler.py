"""Scheduled jobs runner: cart/reservation expiry, stock reset, notification
retries, stuck-workflow detection.

Run: python -m app.workers.scheduler
Jobs claim work with row locks / guarded UPDATEs so multiple scheduler
replicas can't double-process.
"""

import logging
import time
from datetime import datetime, timedelta, timezone

from flask import Flask
from sqlalchemy import func, select, update

from .. import create_app
from ..extensions import db
from ..models import MenuItem, Notification, Order
from ..services import order_service
from ..services.locks import redis_lock

log = logging.getLogger("scheduler")

TICK_SECONDS = 30
PENDING_ORDER_TTL_MINUTES = 75      # 15 minutes grace after a default 60-minute Checkout Session
NOTIFICATION_MAX_ATTEMPTS = 5
STUCK_PREPARING_MINUTES = 60        # alert threshold (logged; ops runbook handles)


def _utcnow():
    return datetime.now(timezone.utc)


def expire_stale_pending_orders() -> int:
    """PENDING orders older than TTL -> FAILED (payment never captured or
    customer abandoned). Guarded UPDATE prevents races with kitchen accept."""
    cutoff = _utcnow() - timedelta(minutes=PENDING_ORDER_TTL_MINUTES)
    stale = list(db.session.scalars(
        select(Order.id).where(Order.status == "PENDING", Order.created_at < cutoff).limit(100)
    ))
    n = 0
    for oid in stale:
        try:
            order_service.transition_order(
                oid, "FAILED", actor="scheduler",
                note="auto-expired: pending timeout",
            )
            n += 1
        except order_service.OrderError:
            pass  # already moved on — fine
    return n


def reset_daily_stock() -> int:
    """Reset sold_today counters at UTC midnight (idempotent per day via
    a marker: only run when the last reset was before today)."""
    today = _utcnow().date()
    marker_key = f"stock_reset:{today.isoformat()}"
    from ..extensions import get_redis
    if not get_redis().set(marker_key, "1", nx=True, ex=86400):
        return 0
    res = db.session.execute(
        update(MenuItem).values(sold_today=0).where(MenuItem.sold_today > 0)
    )
    db.session.commit()
    return res.rowcount or 0


def retry_notifications() -> int:
    """Retry PENDING/FAILED notifications with attempts < MAX (mock sender:
    marks SENT; real providers plug in here)."""
    rows = list(db.session.scalars(
        select(Notification)
        .where(Notification.status.in_(["PENDING", "FAILED"]))
        .where(Notification.attempts < NOTIFICATION_MAX_ATTEMPTS)
        .order_by(Notification.id)
        .limit(100)
        .with_for_update(skip_locked=True)
    ))
    n = 0
    for note in rows:
        note.attempts += 1
        try:
            # Mock send: simulate provider call. Replace with SES/FCM/Twilio.
            note.status = "SENT"
            note.sent_at = _utcnow()
            n += 1
        except Exception as e:
            note.last_error = str(e)
            note.status = "FAILED" if note.attempts < NOTIFICATION_MAX_ATTEMPTS else "DEAD"
    db.session.commit()
    return n


def detect_stuck_orders() -> int:
    """Log orders stuck in PREPARING/READY beyond threshold (alerting hook)."""
    cutoff = _utcnow() - timedelta(minutes=STUCK_PREPARING_MINUTES)
    stuck = db.session.scalar(
        select(func.count(Order.id)).where(
            Order.status.in_(["PREPARING", "READY"]),
            Order.updated_at < cutoff,
        )
    ) or 0
    if stuck:
        log.warning("stuck-orders alert: %d orders in PREPARING/READY > %dm",
                    stuck, STUCK_PREPARING_MINUTES)
    return stuck


def run(app: Flask):
    with app.app_context():
        log.info("scheduler started (tick=%ss)", TICK_SECONDS)
        last_stock_check = None
        while True:
            # Only one scheduler replica runs a tick (lease + safe release)
            with redis_lock("ck:scheduler:tick", ttl_ms=25_000) as lock:
                if lock.acquired:
                    try:
                        exp = expire_stale_pending_orders()
                        if exp:
                            log.info("expired %d stale pending orders", exp)
                        sent = retry_notifications()
                        if sent:
                            log.info("sent %d notifications", sent)
                        detect_stuck_orders()
                        # stock reset once per UTC day
                        if _utcnow().date() != last_stock_check:
                            reset_daily_stock()
                            last_stock_check = _utcnow().date()
                    except Exception:
                        db.session.rollback()
                        log.exception("scheduler tick failed")
            time.sleep(TICK_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run(create_app())
