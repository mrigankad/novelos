"""add project quiet_mode (inline suggestions wait for an idle pause)

Revision ID: e2b9d4f0a611
Revises: c4e7a2b19d05
Create Date: 2026-12-11 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'e2b9d4f0a611'
down_revision = 'c4e7a2b19d05'
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('project')}
    if 'quiet_mode' in cols:
        return
    with op.batch_alter_table('project', schema=None) as batch_op:
        batch_op.add_column(sa.Column('quiet_mode', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    with op.batch_alter_table('project', schema=None) as batch_op:
        batch_op.drop_column('quiet_mode')
