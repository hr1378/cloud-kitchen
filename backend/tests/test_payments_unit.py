"""Unit tests that do not need Flask, Postgres, Redis, or Stripe credentials."""
from decimal import Decimal

import pytest

from app.services.payments import PaymentError, amount_to_minor_units

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("amount", "currency", "expected"),
    [
        ("14.96", "USD", 1496),
        ("0.01", "usd", 1),
        ("101.00", "CAD", 10100),
    ],
)
def test_amount_to_minor_units(amount, currency, expected):
    assert amount_to_minor_units(Decimal(amount), currency) == expected


@pytest.mark.parametrize("amount", ["0", "0.001", "-1.00"])
def test_amount_to_minor_units_rejects_invalid_precision_or_nonpositive(amount):
    with pytest.raises(PaymentError):
        amount_to_minor_units(Decimal(amount), "USD")


def test_amount_to_minor_units_rejects_unsupported_currency_exponent():
    with pytest.raises(PaymentError, match="not configured"):
        amount_to_minor_units(Decimal("10.00"), "JPY")
