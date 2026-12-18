from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index,
    Integer, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Brand(TimestampMixin, db.Model):
    __tablename__ = "brands"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(140), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    kitchens: Mapped[list["Kitchen"]] = relationship(back_populates="brand")


class Kitchen(TimestampMixin, db.Model):
    __tablename__ = "kitchens"

    id: Mapped[int] = mapped_column(primary_key=True)
    brand_id: Mapped[int] = mapped_column(ForeignKey("brands.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    # Simple lat/lng for future geo search; nullable until geocoded
    latitude: Mapped[float | None] = mapped_column()
    longitude: Mapped[float | None] = mapped_column()
    phone: Mapped[str | None] = mapped_column(String(40))
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Capacity: max concurrent orders the kitchen will accept
    max_concurrent_orders: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    avg_prep_minutes: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    min_order_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    # Cuisine/dietary discovery tags, e.g. ["burgers","american"], ["vegetarian"]
    cuisine_tags: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    service_radius_km: Mapped[float] = mapped_column(default=5.0, nullable=False)

    brand: Mapped[Brand] = relationship(back_populates="kitchens")
    categories: Mapped[list["MenuCategory"]] = relationship(back_populates="kitchen")

    __table_args__ = (
        CheckConstraint("max_concurrent_orders > 0", name="ck_kitchens_capacity_positive"),
        CheckConstraint("avg_prep_minutes > 0", name="ck_kitchens_prep_positive"),
        CheckConstraint("delivery_fee >= 0", name="ck_kitchens_fee_nonneg"),
    )


class MenuCategory(TimestampMixin, db.Model):
    __tablename__ = "menu_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    kitchen_id: Mapped[int] = mapped_column(ForeignKey("kitchens.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    kitchen: Mapped[Kitchen] = relationship(back_populates="categories")
    items: Mapped[list["MenuItem"]] = relationship(back_populates="category")

    __table_args__ = (
        UniqueConstraint("kitchen_id", "name", name="uq_category_kitchen_name"),
    )


class MenuItem(TimestampMixin, db.Model):
    __tablename__ = "menu_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    kitchen_id: Mapped[int] = mapped_column(ForeignKey("kitchens.id"), nullable=False)
    category_id: Mapped[int] = mapped_column(ForeignKey("menu_categories.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    image_url: Mapped[str | None] = mapped_column(String(500))
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Daily stock cap; NULL = unlimited
    daily_stock_limit: Mapped[int | None] = mapped_column(Integer)
    # Items sold out for the day tracked separately so availability resets daily
    sold_today: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prep_time_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    # Dietary/allergen/search tags, e.g. ["vegetarian","gluten-free","spicy"]
    dietary_tags: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)

    category: Mapped[MenuCategory] = relationship(back_populates="items")
    option_groups: Mapped[list["ItemOptionGroup"]] = relationship(
        back_populates="item", cascade="all, delete-orphan", order_by="ItemOptionGroup.sort_order"
    )

    __table_args__ = (
        Index("ix_menu_items_kitchen_available", "kitchen_id", "is_available"),
        CheckConstraint("price >= 0", name="ck_items_price_nonneg"),
        CheckConstraint("daily_stock_limit IS NULL OR daily_stock_limit > 0", name="ck_items_stock_pos"),
        CheckConstraint("sold_today >= 0", name="ck_items_sold_nonneg"),
    )


class ItemOptionGroup(TimestampMixin, db.Model):
    __tablename__ = "item_option_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)  # e.g. "Size", "Extras"
    min_select: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_select: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    item: Mapped[MenuItem] = relationship(back_populates="option_groups")
    options: Mapped[list["ItemOption"]] = relationship(
        back_populates="group", cascade="all, delete-orphan", order_by="ItemOption.sort_order"
    )

    __table_args__ = (
        CheckConstraint("min_select >= 0", name="ck_optgroup_min_nonneg"),
        CheckConstraint("max_select >= min_select", name="ck_optgroup_max_gte_min"),
    )


class ItemOption(TimestampMixin, db.Model):
    __tablename__ = "item_options"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("item_option_groups.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    price_delta: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    group: Mapped[ItemOptionGroup] = relationship(back_populates="options")

    __table_args__ = (
        UniqueConstraint("group_id", "name", name="uq_option_group_name"),
        # price_delta may be negative (discount options); the service layer
        # guarantees the resulting unit_price stays >= 0.
        CheckConstraint("price_delta >= -999.99", name="ck_option_delta_bounds"),
    )


# ---------- Orders ----------

ORDER_STATUSES = (
    "PENDING",            # created, awaiting kitchen acceptance / payment capture
    "CONFIRMED",          # kitchen accepted; queued for prep
    "PREPARING",
    "READY",              # food ready, awaiting courier pickup
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
    "FAILED",             # payment or system failure
)

TERMINAL_STATUSES = {"DELIVERED", "CANCELLED", "FAILED"}

# Allowed transitions; anything not listed is rejected by the state machine.
ORDER_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"CONFIRMED", "CANCELLED", "FAILED"},
    "CONFIRMED": {"PREPARING", "CANCELLED"},
    "PREPARING": {"READY", "CANCELLED"},
    "READY": {"OUT_FOR_DELIVERY", "CANCELLED"},
    "OUT_FOR_DELIVERY": {"DELIVERED", "CANCELLED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
    "FAILED": set(),
}


class Order(TimestampMixin, db.Model):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Human-friendly order number, unique
    order_number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    kitchen_id: Mapped[int] = mapped_column(ForeignKey("kitchens.id"), nullable=False)
    # No auth yet: opaque customer reference (session id / phone). Indexed for order history.
    customer_ref: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")
    # Address snapshot at checkout time (orders must survive later address edits)
    delivery_address: Mapped[dict] = mapped_column(JSONB, nullable=False)
    delivery_notes: Mapped[str | None] = mapped_column(Text)
    # Pricing snapshot — never recomputed from live menu prices
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    # Optimistic concurrency: incremented on every status change; clients must send it back
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # Estimated ready time set by kitchen; ETA shown to customer
    estimated_ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_reason: Mapped[str | None] = mapped_column(Text)

    kitchen: Mapped[Kitchen] = relationship()
    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderItem.id"
    )
    events: Mapped[list["OrderEvent"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderEvent.id"
    )
    payment: Mapped["Payment | None"] = relationship(
        back_populates="order", uselist=False, cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','CONFIRMED','PREPARING','READY','OUT_FOR_DELIVERY','DELIVERED','CANCELLED','FAILED')",
            name="ck_orders_status_valid",
        ),
        CheckConstraint("subtotal >= 0 AND total >= 0", name="ck_orders_amounts_nonneg"),
        CheckConstraint("version > 0", name="ck_orders_version_pos"),
        Index("ix_orders_kitchen_status", "kitchen_id", "status"),
        Index("ix_orders_customer_ref", "customer_ref", "created_at"),
    )


class OrderItem(TimestampMixin, db.Model):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False)
    menu_item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)  # snapshot
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)  # snapshot incl. option deltas
    options: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)  # [{group, name, price_delta}]
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)

    order: Mapped[Order] = relationship(back_populates="items")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_orderitems_qty_pos"),
        CheckConstraint("unit_price >= 0 AND line_total >= 0", name="ck_orderitems_amounts_nonneg"),
    )


class OrderEvent(TimestampMixin, db.Model):
    """Append-only audit log for an order. Never updated or deleted by the app."""

    __tablename__ = "order_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)  # e.g. "kitchen:7", "system", "customer"
    note: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    order: Mapped[Order] = relationship(back_populates="events")

    __table_args__ = (
        Index("ix_order_events_order_id", "order_id", "id"),
    )


class User(TimestampMixin, db.Model):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # RBAC: customer | kitchen_operator | chef | delivery_partner | admin
    role: Mapped[str] = mapped_column(String(30), default="customer", nullable=False)
    # kitchen_operator "owner" binding: which kitchen they manage.
    # NULL = unassigned (cannot access any kitchen's staff surfaces).
    kitchen_id: Mapped[int | None] = mapped_column(ForeignKey("kitchens.id"))

    kitchen: Mapped["Kitchen | None"] = relationship()
    tokens: Mapped[list["AuthToken"]] = relationship(back_populates="user", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint(
            "role IN ('customer','kitchen_operator','chef','delivery_partner','admin')",
            name="ck_users_role_valid",
        ),
    )


class AuthToken(TimestampMixin, db.Model):
    """Opaque bearer token; only the SHA-256 hash is stored."""

    __tablename__ = "auth_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="tokens")

    __table_args__ = (
        Index("ix_auth_tokens_user_id", "user_id"),
    )


# ---------- Messaging infrastructure (transactional outbox / inbox / DLQ) ----------

class OutboxEvent(TimestampMixin, db.Model):
    """Transactional outbox: written in the SAME transaction as the domain
    change, then relayed to the message bus. Guarantees no lost events even
    if the broker is down at commit time."""

    __tablename__ = "outbox_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    event_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(40), nullable=False)  # e.g. "order"
    aggregate_id: Mapped[str] = mapped_column(String(40), nullable=False)    # e.g. order id
    ordering_key: Mapped[str] = mapped_column(String(80), nullable=False)    # partition key, e.g. order_id
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_outbox_unpublished", "published_at", "id"),
        Index("ix_outbox_ordering_key", "ordering_key"),
    )


class InboxEvent(TimestampMixin, db.Model):
    """Consumer-side dedup: one row per (consumer, event_id) processed.
    Makes consumers idempotent under at-least-once delivery."""

    __tablename__ = "inbox_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    consumer_name: Mapped[str] = mapped_column(String(80), nullable=False)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("consumer_name", "event_id", name="uq_inbox_consumer_event"),
    )


class ConsumerCursor(TimestampMixin, db.Model):
    """Last outbox id consumed by each consumer (ordering + resume point)."""

    __tablename__ = "consumer_cursors"

    consumer_name: Mapped[str] = mapped_column(String(80), primary_key=True)
    last_outbox_id: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)


class ConsumerFailure(TimestampMixin, db.Model):
    """Retry bookkeeping for failed event processing."""

    __tablename__ = "consumer_failures"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    consumer_name: Mapped[str] = mapped_column(String(80), nullable=False)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    last_error: Mapped[str] = mapped_column(Text, nullable=False)
    next_retry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("consumer_name", "event_id", name="uq_failure_consumer_event"),
        Index("ix_failures_retry", "next_retry_at"),
    )


class DeadLetter(TimestampMixin, db.Model):
    """Poison messages: exceeded max attempts. Replayable via admin API."""

    __tablename__ = "dead_letters"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    consumer_name: Mapped[str] = mapped_column(String(80), nullable=False)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    error: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    failed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    replayed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replay_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        Index("ix_deadletters_unreplayed", "replayed_at"),
    )


class KitchenOrderStats(TimestampMixin, db.Model):
    """CQRS read model: per-kitchen order aggregates maintained by the
    projection consumer. Dashboard reads this instead of scanning orders."""

    __tablename__ = "kitchen_order_stats"

    kitchen_id: Mapped[int] = mapped_column(ForeignKey("kitchens.id"), primary_key=True)
    total_orders: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    pending_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    active_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # CONFIRMED..OUT_FOR_DELIVERY
    delivered_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    cancelled_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    revenue_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), nullable=False)
    revenue_today: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), nullable=False)
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_order_number: Mapped[str | None] = mapped_column(String(20))

    kitchen: Mapped[Kitchen] = relationship()


# ---------- Supporting aggregates: promotions, idempotency, delivery, notifications, audit ----------

class Promotion(db.Model):
    __tablename__ = "promotions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(200))
    # percent_off (0-100) or fixed_amount off the subtotal
    percent_off: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    fixed_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    min_subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    max_discount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    max_uses: Mapped[int | None] = mapped_column(Integer)          # NULL = unlimited
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "(percent_off IS NOT NULL AND percent_off > 0 AND percent_off <= 100) "
            "OR (fixed_amount IS NOT NULL AND fixed_amount > 0)",
            name="ck_promo_value_valid",
        ),
    )


class IdempotencyKey(TimestampMixin, db.Model):
    """Checkout dedup: same Idempotency-Key returns the stored response."""

    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(80), nullable=False)
    response_status: Mapped[int | None] = mapped_column(Integer)
    response_body: Mapped[dict | None] = mapped_column(JSONB)
    # NULL while in-flight; set when response is stored (detects concurrent dupes)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeliveryPartner(TimestampMixin, db.Model):
    __tablename__ = "delivery_partners"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), unique=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    vehicle: Mapped[str | None] = mapped_column(String(60))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    max_concurrent_deliveries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)

    user: Mapped["User | None"] = relationship()

    __table_args__ = (
        CheckConstraint("max_concurrent_deliveries > 0", name="ck_partner_load_pos"),
    )


class Delivery(TimestampMixin, db.Model):
    __tablename__ = "deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True, nullable=False)
    partner_id: Mapped[int | None] = mapped_column(ForeignKey("delivery_partners.id"))
    status: Mapped[str] = mapped_column(String(30), default="UNASSIGNED", nullable=False)
    # pickup/dropoff coordinates snapshotted from kitchen + customer address
    pickup_lat: Mapped[float | None] = mapped_column()
    pickup_lng: Mapped[float | None] = mapped_column()
    dropoff_lat: Mapped[float | None] = mapped_column()
    dropoff_lng: Mapped[float | None] = mapped_column()
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    picked_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    order: Mapped[Order] = relationship()
    partner: Mapped[DeliveryPartner | None] = relationship()

    __table_args__ = (
        CheckConstraint(
            "status IN ('UNASSIGNED','ASSIGNED','PICKED_UP','DELIVERED','CANCELLED')",
            name="ck_deliveries_status_valid",
        ),
        CheckConstraint("version > 0", name="ck_deliveries_version_pos"),
        Index("ix_deliveries_partner_status", "partner_id", "status"),
        Index("ix_deliveries_status", "status"),
    )


class Notification(TimestampMixin, db.Model):
    """Outbound notification records (email/SMS/push stubs) with delivery state."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    channel: Mapped[str] = mapped_column(String(20), nullable=False)  # email|sms|push
    template: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','SENT','FAILED','DEAD')",
            name="ck_notifications_status_valid",
        ),
        Index("ix_notifications_pending", "status", "id"),
    )


class AdminAuditLog(TimestampMixin, db.Model):
    """Append-only audit for privileged actions (refunds, role changes,
    manual overrides, DLQ replays)."""

    __tablename__ = "admin_audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(60), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    ip: Mapped[str | None] = mapped_column(String(60))

    __table_args__ = (
        Index("ix_audit_entity", "entity_type", "entity_id"),
        Index("ix_audit_actor", "actor", "created_at"),
    )


class Payment(TimestampMixin, db.Model):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)  # PENDING/AUTHORIZED/CAPTURED/REFUNDED/FAILED
    provider: Mapped[str] = mapped_column(String(40), default="mock", nullable=False)
    provider_ref: Mapped[str | None] = mapped_column(String(120))
    checkout_session_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    failure_reason: Mapped[str | None] = mapped_column(Text)

    order: Mapped[Order] = relationship(back_populates="payment")

    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_payments_amount_nonneg"),
        CheckConstraint(
            "status IN ('PENDING','AUTHORIZED','CAPTURED','REFUNDED','FAILED')",
            name="ck_payments_status_valid",
        ),
    )
