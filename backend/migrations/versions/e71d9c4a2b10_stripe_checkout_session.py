"""Store the Stripe Checkout Session separately from PaymentIntent refunds."""
from alembic import op
import sqlalchemy as sa

revision = "e71d9c4a2b10"
down_revision = "b7e2c9d14a60"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("payments", sa.Column("checkout_session_id", sa.String(length=120), nullable=True))
    op.create_unique_constraint("uq_payments_checkout_session_id", "payments", ["checkout_session_id"])


def downgrade():
    op.drop_constraint("uq_payments_checkout_session_id", "payments", type_="unique")
    op.drop_column("payments", "checkout_session_id")
