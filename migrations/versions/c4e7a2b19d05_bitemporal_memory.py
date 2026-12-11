"""bi-temporal memory: validity window and supersession

Revision ID: c4e7a2b19d05
Revises: a7c3e1d94b20
Create Date: 2026-12-11 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
import sqlmodel


revision = 'c4e7a2b19d05'
down_revision = 'a7c3e1d94b20'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Pre-migration dev databases made with create_all() already have these columns.
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns('memory')}
    if 'valid_from_chapter' in cols:
        return
    with op.batch_alter_table('memory', schema=None) as batch_op:
        batch_op.add_column(sa.Column('valid_from_chapter', sa.Integer(), nullable=False, server_default='0'))
        batch_op.add_column(sa.Column('valid_to_chapter', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('superseded_by', sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    # Existing facts hold from the chapter they came from (rulings and notes with no chapter hold from 0).
    op.execute("UPDATE memory SET valid_from_chapter = chapter WHERE chapter IS NOT NULL")


def downgrade() -> None:
    with op.batch_alter_table('memory', schema=None) as batch_op:
        batch_op.drop_column('superseded_by')
        batch_op.drop_column('valid_to_chapter')
        batch_op.drop_column('valid_from_chapter')
