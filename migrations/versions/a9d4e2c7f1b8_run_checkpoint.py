"""run checkpoint and resume count: jobs survive a restart

Revision ID: a9d4e2c7f1b8
Revises: a9d2e6b41f07
"""
import sqlalchemy as sa
from alembic import op

revision = 'a9d4e2c7f1b8'
down_revision = 'a9d2e6b41f07'
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('run')}
    with op.batch_alter_table('run') as b:
        if 'checkpoint' not in cols:
            b.add_column(sa.Column('checkpoint', sa.JSON(), nullable=False, server_default='{}'))
        if 'resume_count' not in cols:
            b.add_column(sa.Column('resume_count', sa.Integer(), nullable=False, server_default='0'))


def downgrade() -> None:
    with op.batch_alter_table('run') as b:
        b.drop_column('resume_count')
        b.drop_column('checkpoint')
