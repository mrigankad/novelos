"""indexes for the hot list and recall queries (chapter versions, memory rank, codex, messages)

Revision ID: a9d2e6b41f07
Revises: f3a1c7d2b9e4
Create Date: 2026-12-11 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'a9d2e6b41f07'
down_revision = 'f3a1c7d2b9e4'
branch_labels = None
depends_on = None

# Names are part of the contract (scripts/perf.py and docs/PERFORMANCE.md refer to them).
INDEXES = (
    ('chapterversion', 'ix_chapterversion_chapter_created', ['chapter_id', 'created_at']),
    ('memory', 'ix_memory_project_rank', ['project_id', 'pinned', 'importance', 'created_at']),
    ('codexentry', 'ix_codexentry_project_kind_name', ['project_id', 'kind', 'name']),
    ('message', 'ix_message_thread_created', ['thread_id', 'created_at']),
)


def _existing(table: str) -> set[str]:
    return {ix['name'] for ix in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    for table, name, cols in INDEXES:
        if name not in _existing(table):
            op.create_index(name, table, cols, unique=False)


def downgrade() -> None:
    for table, name, _cols in INDEXES:
        if name in _existing(table):
            op.drop_index(name, table_name=table)
