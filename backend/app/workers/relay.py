"""Outbox relay: publishes unpublished outbox_events to the event bus.

Run: python -m app.workers.relay
Idempotent & multi-instance safe: rows are claimed with FOR UPDATE SKIP LOCKED
and only marked published after a successful publish.
"""

import logging
import time

from flask import Flask

from .. import create_app
from ..extensions import db
from ..models import OutboxEvent
from ..services import events as event_svc

log = logging.getLogger("relay")
POLL_SECONDS = 0.5
BATCH = 100


def run(app: Flask):
    with app.app_context():
        bus = event_svc.get_event_bus()
        log.info("relay started (bus=%s)", app.config["EVENT_BUS"])
        while True:
            try:
                rows = event_svc.unpublished_batch(BATCH)
                for row in rows:
                    try:
                        bus.publish(row.payload)
                        row.published_at = db.func.now()
                    except Exception:
                        log.exception("publish failed for outbox %s", row.id)
                        # leave published_at NULL -> retried next cycle
                if rows:
                    db.session.commit()
            except Exception:
                db.session.rollback()
                log.exception("relay cycle failed")
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run(create_app())
