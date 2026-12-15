"""user kitchen assignment (owner binding for kitchen_operator)

Revision ID: c8e4f2a1b3d5
Revises: 4d2ed02becf8
Create Date: 2026-12-15

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c8e4f2a1b3d5'
down_revision = '4d2ed02becf8'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('kitchen_id', sa.Integer(), nullable=True))
        batch_op.create_index('ix_users_kitchen_id', ['kitchen_id'], unique=False)
        batch_op.create_foreign_key('fk_users_kitchen_id', 'kitchens', ['kitchen_id'], ['id'])


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_constraint('fk_users_kitchen_id', type_='foreignkey')
        batch_op.drop_index('ix_users_kitchen_id')
        batch_op.drop_column('kitchen_id')
