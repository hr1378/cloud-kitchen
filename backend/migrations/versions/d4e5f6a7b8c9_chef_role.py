"""add chef role to users role check constraint

Revision ID: d4e5f6a7b8c9
Revises: c8e4f2a1b3d5
Create Date: 2026-12-15

"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'd4e5f6a7b8c9'
down_revision = 'c8e4f2a1b3d5'
branch_labels = None
depends_on = None


def upgrade():
    # The role check constraint lives in model metadata; ensure the DB
    # enforces the same set including 'chef'.
    op.create_check_constraint(
        "ck_users_role_valid", "users",
        "role IN ('customer','kitchen_operator','chef','delivery_partner','admin')",
    )


def downgrade():
    op.drop_constraint("ck_users_role_valid", "users", type_="check")
