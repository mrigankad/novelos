"""add continuity states and guardian findings

Revision ID: a7c3e1d94b20
Revises: 8f85054ff0fa
Create Date: 2026-12-11 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
import sqlmodel


revision = 'a7c3e1d94b20'
down_revision = '8f85054ff0fa'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Pre-migration dev databases made with create_all() may already have these tables.
    insp = sa.inspect(op.get_bind())
    if not insp.has_table('entitystate'):
        op.create_table('entitystate',
        sa.Column('id', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column('project_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('codex_entry_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('state', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('chapter', sa.Integer(), nullable=False),
        sa.Column('note', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['codex_entry_id'], ['codexentry.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_id'], ['project.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('entitystate', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_entitystate_chapter'), ['chapter'], unique=False)
            batch_op.create_index(batch_op.f('ix_entitystate_codex_entry_id'), ['codex_entry_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_entitystate_created_at'), ['created_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_entitystate_project_id'), ['project_id'], unique=False)
    if not insp.has_table('guardianfinding'):
        op.create_table('guardianfinding',
        sa.Column('id', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column('project_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('key', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('severity', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('kind', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('message', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('chapter_a', sa.Integer(), nullable=False),
        sa.Column('chapter_b', sa.Integer(), nullable=False),
        sa.Column('spans', sa.JSON(), nullable=False),
        sa.Column('run_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['project.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('guardianfinding', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_guardianfinding_created_at'), ['created_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_guardianfinding_key'), ['key'], unique=False)
            batch_op.create_index(batch_op.f('ix_guardianfinding_project_id'), ['project_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('guardianfinding', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_guardianfinding_project_id'))
        batch_op.drop_index(batch_op.f('ix_guardianfinding_key'))
        batch_op.drop_index(batch_op.f('ix_guardianfinding_created_at'))
    op.drop_table('guardianfinding')
    with op.batch_alter_table('entitystate', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_entitystate_project_id'))
        batch_op.drop_index(batch_op.f('ix_entitystate_created_at'))
        batch_op.drop_index(batch_op.f('ix_entitystate_codex_entry_id'))
        batch_op.drop_index(batch_op.f('ix_entitystate_chapter'))
    op.drop_table('entitystate')
