"""allow negative option price deltas

Revision ID: a1b2c3d4e5f6
Revises: 80820f4167d9
Create Date: 2026-12-10
"""
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "80820f4167d9"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("ck_option_delta_nonneg", "item_options", type_="check")
    op.create_check_constraint(
        "ck_option_delta_bounds", "item_options", "price_delta >= -999.99"
    )


def downgrade():
    op.drop_constraint("ck_option_delta_bounds", "item_options", type_="check")
    op.create_check_constraint(
        "ck_option_delta_nonneg", "item_options", "price_delta >= 0"
    )
