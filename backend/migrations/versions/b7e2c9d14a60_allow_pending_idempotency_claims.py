"""Allow idempotency rows to reserve an in-flight checkout."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b7e2c9d14a60"
down_revision = ("c8e4f2a1b3d5", "4d2ed02becf8")
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("idempotency_keys", "response_status", existing_type=sa.Integer(), nullable=True)
    op.alter_column("idempotency_keys", "response_body", existing_type=postgresql.JSONB(), nullable=True)


def downgrade():
    op.execute("DELETE FROM idempotency_keys WHERE response_status IS NULL OR response_body IS NULL")
    op.alter_column("idempotency_keys", "response_body", existing_type=postgresql.JSONB(), nullable=False)
    op.alter_column("idempotency_keys", "response_status", existing_type=sa.Integer(), nullable=False)
