"""Every Alembic revision can be downgraded and upgraded again.

Runs on SQLite by default and on Postgres when NOVEL_OS_TEST_DATABASE_URL is set
(see tests/conftest.py).
"""

from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

HEAD = "f3a1c7d2b9e4"


def _fresh(isolated_database):
    from server import db

    db.reset_engine()
    return db


def _versions(db) -> list[str]:
    with db.engine().connect() as conn:
        return conn.execute(text("select version_num from alembic_version")).scalars().all()


def _schema(db) -> dict[str, list[str]]:
    insp = inspect(db.engine())
    return {t: sorted(c["name"] for c in insp.get_columns(t))
            for t in sorted(insp.get_table_names()) if t != "alembic_version"}


def test_upgrade_downgrade_base_upgrade(isolated_database):
    db = _fresh(isolated_database)
    cfg = db._alembic_config()

    command.upgrade(cfg, "head")
    assert _versions(db) == [HEAD]
    at_head = _schema(db)
    assert "chapter" in at_head

    command.downgrade(cfg, "base")
    assert _versions(db) == []
    assert _schema(db) == {}

    command.upgrade(cfg, "head")
    assert _versions(db) == [HEAD]
    assert _schema(db) == at_head
    db.reset_engine()


def test_each_revision_downgrades_and_reupgrades(isolated_database):
    """Climb one revision at a time; at each level undo the revision and redo it.

    A single broken downgrade is then reported against the revision that owns it.
    """
    db = _fresh(isolated_database)
    cfg = db._alembic_config()
    command.upgrade(cfg, "head")
    at_head = _schema(db)
    command.downgrade(cfg, "base")

    oldest_first = list(reversed(list(ScriptDirectory.from_config(cfg).walk_revisions())))
    for rev in oldest_first:
        command.upgrade(cfg, rev.revision)
        here = _schema(db)
        command.downgrade(cfg, "-1")
        command.upgrade(cfg, "+1")
        assert _schema(db) == here, f"schema drifted round-tripping {rev.revision}"
    assert _versions(db) == [HEAD]
    assert _schema(db) == at_head
    db.reset_engine()
