"""Mock payment provider.

Replace `charge`/`refund` with a real provider (Stripe etc.) behind this
interface. The rest of the order flow only depends on these two functions.
"""

import logging
import uuid
from decimal import Decimal

log = logging.getLogger(__name__)


class PaymentError(Exception):
    pass


def charge(amount: Decimal, currency: str, order_number: str) -> str:
    """Authorize+capture a payment. Returns provider reference."""
    ref = f"mock_pay_{uuid.uuid4().hex[:16]}"
    log.info("mock charge %s %s for order %s -> %s", amount, currency, order_number, ref)
    return ref


def refund(provider_ref: str, amount: Decimal) -> str:
    ref = f"mock_refund_{uuid.uuid4().hex[:16]}"
    log.info("mock refund %s of %s -> %s", amount, provider_ref, ref)
    return ref
