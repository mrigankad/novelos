"""one release row per project and store (dedupe first, then UNIQUE(project_id, store))

Revision ID: 6723c98ce85b
Revises: 9c8673acdcf2
"""
import json

import sqlalchemy as sa
from alembic import op

revision = '6723c98ce85b'
down_revision = '9c8673acdcf2'
branch_labels = None
depends_on = None


def _dedupe(conn) -> None:
    """Keep the most recently updated row per (project, store); fold the others into it so no
    checklist tick or note is lost, then delete them."""
    rows = conn.execute(sa.text(
        "SELECT id, project_id, store, status, checklist, notes, updated_at FROM release "
        "ORDER BY updated_at DESC, id")).fetchall()
    groups: dict[tuple, list] = {}
    for r in rows:
        groups.setdefault((r[1], r[2]), []).append(r)
    for (_pid, _store), members in groups.items():
        if len(members) < 2:
            continue
        keep = members[0]
        checklist = json.loads(keep[4]) if isinstance(keep[4], str) else (keep[4] or {})
        notes = keep[5] or ""
        for other in members[1:]:
            extra = json.loads(other[4]) if isinstance(other[4], str) else (other[4] or {})
            for k, v in extra.items():
                checklist.setdefault(k, v)
            if not notes and other[5]:
                notes = other[5]
            conn.execute(sa.text("DELETE FROM release WHERE id = :i"), {"i": other[0]})
        conn.execute(sa.text("UPDATE release SET checklist = :c, notes = :n WHERE id = :i"),
                     {"c": json.dumps(checklist), "n": notes, "i": keep[0]})


def upgrade() -> None:
    conn = op.get_bind()
    # A database made by create_all before migrations existed already has the constraint.
    if any(u['name'] == 'uq_release_project_store' for u in sa.inspect(conn).get_unique_constraints('release')):
        return
    _dedupe(conn)
    with op.batch_alter_table('release') as b:
        b.create_unique_constraint('uq_release_project_store', ['project_id', 'store'])


def downgrade() -> None:
    with op.batch_alter_table('release') as b:
        b.drop_constraint('uq_release_project_store', type_='unique')
