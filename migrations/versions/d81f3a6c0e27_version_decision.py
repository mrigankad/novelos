"""calibrated judge: record judge predictions and author decisions on proposed versions

Revision ID: d81f3a6c0e27
Revises: c4e7a2b19d05
Create Date: 2026-12-11 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
import sqlmodel


revision = 'd81f3a6c0e27'
down_revision = 'c4e7a2b19d05'
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if insp.has_table('versiondecision'):
        return  # dev databases made with create_all() already have it
    op.create_table('versiondecision',
    sa.Column('id', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
    sa.Column('project_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('version_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('chapter', sa.Integer(), nullable=False),
    sa.Column('agent_id', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('judge_prefers', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('decision', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('decided_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['project_id'], ['project.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['version_id'], ['chapterversion.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('versiondecision', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_versiondecision_chapter'), ['chapter'], unique=False)
        batch_op.create_index(batch_op.f('ix_versiondecision_created_at'), ['created_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_versiondecision_decision'), ['decision'], unique=False)
        batch_op.create_index(batch_op.f('ix_versiondecision_project_id'), ['project_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_versiondecision_version_id'), ['version_id'], unique=True)


def downgrade() -> None:
    op.drop_table('versiondecision')
