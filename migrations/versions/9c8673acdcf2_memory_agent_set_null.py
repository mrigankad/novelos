"""memory.agent_id: deleting an agent keeps its memories (SET NULL, was CASCADE)

Revision ID: 9c8673acdcf2
Revises: a9d4e2c7f1b8
"""
import sqlalchemy as sa
from alembic import op

revision = '9c8673acdcf2'
down_revision = 'a9d4e2c7f1b8'
branch_labels = None
depends_on = None

FK_NAME = 'fk_memory_agent_id_agent'


def _fk_ondelete(conn) -> str:
    if conn.dialect.name == 'sqlite':
        # SQLite reports the FK only through PRAGMA; read the ondelete it actually has.
        rows = conn.execute(sa.text("PRAGMA foreign_key_list('memory')")).fetchall()
        for row in rows:
            if row[3] == 'agent_id':
                return (row[6] or '').upper()
        return ''
    for fk in sa.inspect(conn).get_foreign_keys('memory'):
        if fk.get('constrained_columns') == ['agent_id']:
            return ((fk.get('options') or {}).get('ondelete') or '').upper()
    return ''


def _set_ondelete(ondelete: str | None) -> None:
    conn = op.get_bind()
    if conn.dialect.name == 'sqlite':
        # Unnamed FKs cannot be dropped on SQLite; name them via the naming convention, then rebuild.
        with op.batch_alter_table('memory', recreate='always', naming_convention={
                "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}) as b:
            b.drop_constraint('fk_memory_agent_id_agent', type_='foreignkey')
            b.create_foreign_key(FK_NAME, 'agent', ['agent_id'], ['id'], ondelete=ondelete)
    else:
        # The name depends on history: Postgres' default first, FK_NAME once this migration has run.
        for fk in sa.inspect(conn).get_foreign_keys('memory'):
            if fk.get('constrained_columns') == ['agent_id']:
                op.drop_constraint(fk['name'], 'memory', type_='foreignkey')
        op.create_foreign_key(FK_NAME, 'memory', 'agent', ['agent_id'], ['id'], ondelete=ondelete)


def upgrade() -> None:
    conn = op.get_bind()
    if _fk_ondelete(conn) == 'SET NULL':
        return
    _set_ondelete('SET NULL')


def downgrade() -> None:
    conn = op.get_bind()
    if _fk_ondelete(conn) == 'CASCADE':
        return
    _set_ondelete('CASCADE')
