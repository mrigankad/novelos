"""chapter version draft_id link for alternates

Revision ID: f3a1c7d2b9e4
Revises: e2b9d4f0a611
"""
import re

import sqlalchemy as sa
from alembic import op

revision = 'f3a1c7d2b9e4'
down_revision = 'e2b9d4f0a611'
branch_labels = None
depends_on = None

_REF = re.compile(r"of draft (\w+)\s*$")


def upgrade() -> None:
    conn = op.get_bind()
    cols = {c['name'] for c in sa.inspect(conn).get_columns('chapterversion')}
    if 'draft_id' not in cols:
        with op.batch_alter_table('chapterversion') as b:
            b.add_column(sa.Column('draft_id', sa.String(), nullable=True))
            b.create_index('ix_chapterversion_draft_id', ['draft_id'])
    rows = conn.execute(sa.text("SELECT id, note FROM chapterversion "
                                "WHERE kind = 'candidate' AND draft_id IS NULL")).fetchall()
    for vid, note in rows:
        m = _REF.search(note or "")
        if m:
            conn.execute(sa.text("UPDATE chapterversion SET draft_id = :d WHERE id = :i"), {"d": m.group(1), "i": vid})


def downgrade() -> None:
    with op.batch_alter_table('chapterversion') as b:
        b.drop_index('ix_chapterversion_draft_id')
        b.drop_column('draft_id')
