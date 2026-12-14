"""Consumer framework: at-least-once, idempotent, ordered, with retries + DLQ.

Delivery model
--------------
- Source of truth is the outbox table (already ordered by id ~= insertion order;
  ordering_key groups events per aggregate for partitioned consumers).
- Each consumer keeps a cursor (consumer_cursors) and an inbox dedup record
  (inbox_events, unique on consumer+event_id) -> handlers may run more than
  once but effects are applied once (handlers must also be idempotent upserts).
- Handler failure -> consumer_failures row with exponential backoff
  (2^attempts seconds, capped). After MAX_ATTEMPTS -> dead_letters + cursor
  advances (poison message quarantined, not blocking the stream).
- Dead letters are replayable via POST /api/v1/admin/events/dead-letters/:id/replay.

Run a consumer: python -m app.workers.consumer --name kitchen-stats
"""

import argparse
import logging
import time
from datetime import datetime, timedelta, timezone

from flask import Flask
from sqlalchemy import select

from .. import create_app
from ..extensions import db
from ..models import (
    ConsumerCursor, ConsumerFailure, DeadLetter, InboxEvent, OutboxEvent,
)

log = logging.getLogger("consumer")

POLL_SECONDS = 0.5
BATCH = 50
MAX_ATTEMPTS = 5
BASE_BACKOFF_SECONDS = 2
MAX_BACKOFF_SECONDS = 300


def _utcnow():
    return datetime.now(timezone.utc)


def get_cursor(db_session, name: str) -> int:
    cur = db_session.get(ConsumerCursor, name)
    if cur is None:
        cur = ConsumerCursor(consumer_name=name, last_outbox_id=0)
        db_session.add(cur)
        db_session.flush()
    return cur.last_outbox_id


def advance_cursor(db_session, name: str, outbox_id: int):
    cur = db_session.get(ConsumerCursor, name)
    if cur is None:
        cur = ConsumerCursor(consumer_name=name, last_outbox_id=outbox_id)
        db_session.add(cur)
    elif outbox_id > cur.last_outbox_id:
        cur.last_outbox_id = outbox_id


def already_processed(db_session, name: str, event_id: str) -> bool:
    return db_session.scalar(
        select(InboxEvent.id).where(
            InboxEvent.consumer_name == name, InboxEvent.event_id == event_id
        )
    ) is not None


def mark_processed(db_session, name: str, event_id: str):
    db_session.add(InboxEvent(consumer_name=name, event_id=event_id))


def process_event(name: str, handlers: dict, payload: dict) -> bool:
    """Returns True if handled (or intentionally skipped), False on failure."""
    event_type = payload.get("type")
    handler = handlers.get(event_type)
    if handler is None:
        log.debug("no handler for %s; skipping", event_type)
        return True
    try:
        handler(payload)
        return True
    except Exception as e:
        log.exception("handler failed for %s (%s)", event_type, payload.get("event_id"))
        raise _HandlerFailure(str(e))


class _HandlerFailure(Exception):
    pass


def record_failure(db_session, name: str, event_id: str, payload: dict, error: str):
    f = db_session.scalar(
        select(ConsumerFailure).where(
            ConsumerFailure.consumer_name == name,
            ConsumerFailure.event_id == event_id,
        )
    )
    now = _utcnow()
    if f is None:
        f = ConsumerFailure(
            consumer_name=name, event_id=event_id, payload=payload,
            attempts=1, last_error=error,
            next_retry_at=now + timedelta(seconds=BASE_BACKOFF_SECONDS),
        )
        db_session.add(f)
    else:
        f.attempts += 1
        f.last_error = error
        backoff = min(BASE_BACKOFF_SECONDS ** f.attempts, MAX_BACKOFF_SECONDS)
        f.next_retry_at = now + timedelta(seconds=backoff)
    return f


def dead_letter(db_session, name: str, event_id: str, payload: dict, error: str, attempts: int):
    db_session.add(DeadLetter(
        consumer_name=name, event_id=event_id,
        event_type=payload.get("type", "unknown"), payload=payload,
        error=error, attempts=attempts,
    ))


def run_consumer(app: Flask, name: str, handlers: dict):
    log.info("consumer %s started", name)
    with app.app_context():
        while True:
            try:
                _cycle(name, handlers)
            except Exception:
                db.session.rollback()
                log.exception("consumer %s cycle failed", name)
            time.sleep(POLL_SECONDS)


def _cycle(name: str, handlers: dict):
    # 1) retry due failures first
    due = list(db.session.scalars(
        select(ConsumerFailure).where(ConsumerFailure.next_retry_at <= _utcnow()).limit(BATCH)
    ))
    for f in due:
        _attempt(name, handlers, f.event_id, f.payload, failure_row=f)

    # 2) consume new outbox rows after cursor
    cursor = get_cursor(db.session, name)
    rows = list(db.session.scalars(
        select(OutboxEvent)
        .where(OutboxEvent.id > cursor)
        .order_by(OutboxEvent.id)
        .limit(BATCH)
    ))
    for row in rows:
        _attempt(name, handlers, row.event_id, row.payload, outbox_id=row.id)
    db.session.commit()


def _attempt(name: str, handlers: dict, event_id: str, payload: dict,
             outbox_id: int | None = None, failure_row: ConsumerFailure | None = None):
    # dedup: skip if this consumer already processed the event
    if already_processed(db.session, name, event_id):
        if outbox_id:
            advance_cursor(db.session, name, outbox_id)
        if failure_row:
            db.session.delete(failure_row)
        return

    try:
        process_event(name, handlers, payload)
        mark_processed(db.session, name, event_id)
        if failure_row:
            db.session.delete(failure_row)
    except _HandlerFailure as e:
        if failure_row is None:
            failure_row = record_failure(db.session, name, event_id, payload, str(e))
        else:
            failure_row.attempts += 1
            failure_row.last_error = str(e)
            backoff = min(BASE_BACKOFF_SECONDS ** failure_row.attempts, MAX_BACKOFF_SECONDS)
            failure_row.next_retry_at = _utcnow() + timedelta(seconds=backoff)
        if failure_row.attempts >= MAX_ATTEMPTS:
            dead_letter(db.session, name, event_id, payload, str(e), failure_row.attempts)
            mark_processed(db.session, name, event_id)  # quarantine: stop retrying
            db.session.delete(failure_row)
            log.error("dead-lettered %s for consumer %s", event_id, name)
        # cursor still advances past the event; retries are driven by failure rows

    if outbox_id:
        advance_cursor(db.session, name, outbox_id)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--handlers", default=None,
                    help="handler registry key (defaults to --name)")
    args = ap.parse_args()

    from . import handlers as handler_mod
    registry = {
        "kitchen-stats": handler_mod.kitchen_stats_handlers,
        "notifications": handler_mod.notification_handlers,
    }
    key = args.handlers or args.name
    run_consumer(create_app(), args.name, registry[key])
