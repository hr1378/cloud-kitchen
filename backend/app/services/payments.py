"""Payment provider boundary for development mocks and hosted Stripe Checkout."""
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from flask import current_app


class PaymentError(Exception):
    pass


SUPPORTED_TWO_DECIMAL_CURRENCIES = {"USD", "EUR", "GBP", "CAD", "AUD", "NZD", "CHF", "SGD"}


def amount_to_minor_units(amount: Decimal, currency: str) -> int:
    """Convert supported two-decimal currencies without silently rounding."""
    if currency.upper() not in SUPPORTED_TWO_DECIMAL_CURRENCIES:
        raise PaymentError(f"Stripe currency {currency} is not configured for two-decimal amounts")
    minor = Decimal(amount) * 100
    if minor != minor.to_integral_value() or minor < 1:
        raise PaymentError("Payment amount must be at least one minor currency unit")
    return int(minor)


def _stripe_client():
    import stripe
    key = current_app.config.get("STRIPE_SECRET_KEY")
    if not key:
        raise PaymentError("Stripe is not configured")
    stripe.api_key = key
    return stripe


def charge(amount: Decimal, currency: str, order_number: str) -> str:
    """Development-only simulated capture."""
    from uuid import uuid4
    return f"mock_{order_number}_{uuid4().hex[:12]}"


def create_checkout_session(order, idempotency_key: str):
    """Create a Stripe-hosted, one-time payment page for a persisted order."""
    client = _stripe_client()
    success_url = current_app.config.get("STRIPE_SUCCESS_URL")
    cancel_url = current_app.config.get("STRIPE_CANCEL_URL")
    if not success_url or not cancel_url:
        raise PaymentError("Stripe success and cancel URLs must be configured")
    cents = amount_to_minor_units(Decimal(order.total), order.currency)
    ttl_minutes = int(current_app.config.get("STRIPE_CHECKOUT_TTL_MINUTES", 60))
    if ttl_minutes < 30 or ttl_minutes > 1440:
        raise PaymentError("Stripe Checkout expiry must be between 30 minutes and 24 hours")
    try:
        session = client.checkout.Session.create(
            mode="payment",
            line_items=[{
                "quantity": 1,
                "price_data": {
                    "currency": order.currency.lower(),
                    "unit_amount": cents,
                    "product_data": {"name": f"Order {order.order_number}"},
                },
            }],
            client_reference_id=str(order.id),
            metadata={"order_id": str(order.id)},
            payment_intent_data={"metadata": {"order_id": str(order.id)}},
            success_url=success_url,
            cancel_url=cancel_url,
            expires_at=int((datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).timestamp()),
            idempotency_key=idempotency_key,
        )
    except Exception as exc:
        raise PaymentError("Could not start Stripe Checkout") from exc
    if not session.get("id") or not session.get("url"):
        raise PaymentError("Stripe returned an incomplete Checkout Session")
    return session


def construct_webhook_event(payload: bytes, signature: str):
    secret = current_app.config.get("STRIPE_WEBHOOK_SECRET")
    if not secret:
        raise PaymentError("Stripe webhook secret is not configured")
    try:
        return _stripe_client().Webhook.construct_event(payload, signature, secret)
    except Exception as exc:
        raise PaymentError("Invalid Stripe webhook signature") from exc


def expire_checkout_session(session_id: str):
    client = _stripe_client()
    try:
        return client.checkout.Session.expire(session_id)
    except Exception as exc:
        raise PaymentError("Could not expire Stripe Checkout session") from exc


def refund(provider_ref: str, amount: Decimal | None = None) -> str:
    """Refund a Stripe PaymentIntent or return a mock refund reference."""
    if provider_ref.startswith("mock_"):
        from uuid import uuid4
        return f"mock_refund_{uuid4().hex[:12]}"
    client = _stripe_client()
    try:
        result = client.Refund.create(
            payment_intent=provider_ref,
            **({"amount": int(Decimal(amount) * 100)} if amount is not None else {}),
            idempotency_key=f"refund:{provider_ref}",
        )
        return result.id
    except Exception as exc:
        raise PaymentError("Stripe refund failed") from exc
