"""Messaging tests: outbox, inbox dedup, retries, DLQ, projection rebuild."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.extensions import db
from app.models import (
    ConsumerFailure, DeadLetter, InboxEvent, KitchenOrderStats, OutboxEvent,
)
from app.services import order_service
from app.workers import consumer as consumer_mod
from app.workers import handlers as handler_mod
from app.workers.backfill import rebuild
from conftest import order_body


def mkline(kitchen, qty=1):
    return {"menu_item_id": kitchen["item"], "quantity": qty,
            "options": [{"group_id": kitchen["group"], "option_id": kitchen["option"]}]}


def test_outbox_written_with_order(app, kitchen):
    with app.app_context():
        order = order_service.create_order(
            kitchen["kitchen"], "m1", [mkline(kitchen)], {"line1": "x"})
        ev = db.session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.event_type == "order.created",
            ).order_by(OutboxEvent.id.desc()).limit(1)
        )
        assert ev is not None
        assert ev.payload["data"]["order_id"] == order.id
        assert ev.payload["ordering_key"] == str(order.id)
        assert ev.payload["version"] == 1


def test_projection_updated_by_handler(app, kitchen):
    """kitchen-stats handler maintains the read model (idempotent upsert)."""
    with app.app_context():
        order = order_service.create_order(
            kitchen["kitchen"], "m2", [mkline(kitchen)], {"line1": "x"})
        order_service.transition_order(order.id, "CONFIRMED", actor="t")
        # Delta-based counters are guarded by inbox dedup (consumer level),
        # not by re-invoking the handler — apply each event once here.
        for ev_type, data in [
            ("order.created", {"order_id": order.id, "kitchen_id": kitchen["kitchen"],
                               "total": "14.96", "order_number": "X1"}),
            ("order.status_changed", {"order_id": order.id, "kitchen_id": kitchen["kitchen"],
                                      "from_status": "PENDING", "to_status": "CONFIRMED",
                                      "order_number": "X1", "total": "14.96"}),
        ]:
            handler_mod.kitchen_stats_handlers[ev_type]({"type": ev_type, "data": data})
        db.session.commit()

        row = db.session.get(KitchenOrderStats, kitchen["kitchen"])
        assert row.total_orders == 1
        assert row.active_count == 1
        assert row.pending_count == 0


def test_inbox_dedup(app):
    with app.app_context():
        db.session.add(InboxEvent(consumer_name="t", event_id="evt-1"))
        db.session.commit()
        assert consumer_mod.already_processed(db.session, "t", "evt-1")
        assert not consumer_mod.already_processed(db.session, "t", "evt-2")


def test_retry_then_dead_letter(app):
    """A poison event retries with backoff then lands in dead_letters."""
    with app.app_context():
        calls = {"n": 0}

        def bad(payload):
            calls["n"] += 1
            raise RuntimeError("boom")

        handlers = {"order.broken": bad}
        payload = {"type": "order.broken", "event_id": "evt-bad", "data": {}}

        for _ in range(consumer_mod.MAX_ATTEMPTS):
            consumer_mod._attempt("test-consumer", handlers, "evt-bad", payload)
            db.session.commit()

        dl = db.session.scalar(select(DeadLetter).where(DeadLetter.event_id == "evt-bad"))
        assert dl is not None
        assert dl.attempts == consumer_mod.MAX_ATTEMPTS
        # cursor-style: event marked processed so stream isn't blocked
        assert consumer_mod.already_processed(db.session, "test-consumer", "evt-bad")


def test_failure_backoff_scheduling(app):
    with app.app_context():
        f = consumer_mod.record_failure(db.session, "c", "e1", {}, "err")
        db.session.commit()
        first_retry = f.next_retry_at
        assert first_retry > datetime.now(timezone.utc)
        f2 = consumer_mod.record_failure(db.session, "c", "e1", {}, "err2")
        db.session.commit()
        assert f2.attempts == 2
        assert f2.next_retry_at > first_retry  # exponential


def test_backfill_rebuilds_projection(app, kitchen):
    """Rebuild derives stats purely from orders — replay/rebuild procedure."""
    with app.app_context():
        order = order_service.create_order(
            kitchen["kitchen"], "m3", [mkline(kitchen)], {"line1": "x"})
        order_service.transition_order(order.id, "CONFIRMED", actor="t")
        order_service.transition_order(order.id, "CANCELLED", actor="t")

        # corrupt the projection, then rebuild
        row = db.session.get(KitchenOrderStats, kitchen["kitchen"])
        if row:
            row.total_orders = 999
            db.session.commit()

        rebuild(app)
        row = db.session.get(KitchenOrderStats, kitchen["kitchen"])
        assert row.total_orders >= 1
        assert row.cancelled_count >= 1
        assert row.total_orders != 999
