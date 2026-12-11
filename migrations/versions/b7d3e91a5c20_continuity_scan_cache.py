"""persisted continuity scan cache (per-chapter scans and the Codex snapshots behind them)

Revision ID: b7d3e91a5c20
Revises: 6723c98ce85b
Create Date: 2026-12-11 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
import sqlmodel


revision = 'b7d3e91a5c20'
down_revision = '6723c98ce85b'
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    # A database made by create_all before migrations existed already has these tables.
    if 'continuityscan' not in _tables():
        _create_scan()
    if 'continuitycodexsnapshot' not in _tables():
        _create_snapshot()


def _create_scan() -> None:
    op.create_table(
        'continuityscan',
        sa.Column('id', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column('project_id', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column('chapter_id', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column('chapter_number', sa.Integer(), nullable=False),
        sa.Column('content_hash', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column('codex_sig', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column('matched', sa.JSON(), nullable=False),
        sa.Column('events', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['chapter_id'], ['chapter.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_id'], ['project.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('chapter_id', 'content_hash', 'codex_sig', name='uq_continuityscan_key'),
    )
    op.create_index(op.f('ix_continuityscan_chapter_id'), 'continuityscan', ['chapter_id'], unique=False)
    op.create_index(op.f('ix_continuityscan_project_id'), 'continuityscan', ['project_id'], unique=False)
    op.create_index(op.f('ix_continuityscan_created_at'), 'continuityscan', ['created_at'], unique=False)


def _create_snapshot() -> None:
    op.create_table(
        'continuitycodexsnapshot',
        sa.Column('id', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column('project_id', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column('codex_sig', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column('entries', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['project.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'codex_sig', name='uq_continuitycodexsnapshot_key'),
    )
    op.create_index(op.f('ix_continuitycodexsnapshot_project_id'), 'continuitycodexsnapshot',
                    ['project_id'], unique=False)
    op.create_index(op.f('ix_continuitycodexsnapshot_created_at'), 'continuitycodexsnapshot',
                    ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_continuitycodexsnapshot_created_at'), table_name='continuitycodexsnapshot')
    op.drop_index(op.f('ix_continuitycodexsnapshot_project_id'), table_name='continuitycodexsnapshot')
    op.drop_table('continuitycodexsnapshot')
    op.drop_index(op.f('ix_continuityscan_created_at'), table_name='continuityscan')
    op.drop_index(op.f('ix_continuityscan_project_id'), table_name='continuityscan')
    op.drop_index(op.f('ix_continuityscan_chapter_id'), table_name='continuityscan')
    op.drop_table('continuityscan')
