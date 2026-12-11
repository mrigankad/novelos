"""Migration 6723c98ce85b: duplicate release rows are folded into one before UNIQUE(project_id, store)."""

from sqlalchemy import text

from server import db


def test_duplicate_release_rows_are_merged_then_made_unique(tmp_path, monkeypatch):
    from alembic import command

    monkeypatch.setenv("NOVEL_OS_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("NOVEL_OS_DATABASE_URL", raising=False)
    db.reset_engine()
    cfg = db._alembic_config()
    with db.engine().begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "9c8673acdcf2")
        conn.execute(text("insert into project (id, title, author, genre, premise, bible, target_words, status, "
                          "created_at, updated_at) values ('p1', 'Dup', '', '', '', '{}', 1, 'drafting', "
                          "'2026-01-01', '2026-01-01')"))
        conn.execute(text("insert into release (id, project_id, store, status, checklist, notes, updated_at) values "
                          "('old', 'p1', 'kdp', 'todo', '{\"cover\": true}', '', '2026-01-01 10:00:00'),"
                          "('new', 'p1', 'kdp', 'todo', '{\"isbn\": true}', 'Ask about ISBN', '2026-02-01 10:00:00'),"
                          "('solo', 'p1', 'kobo', 'todo', '{}', '', '2026-01-01 10:00:00')"))
    db.reset_engine()
    with db.engine().begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    with db.engine().connect() as conn:
        rows = conn.execute(text("select id, store, checklist, notes from release where project_id='p1' "
                                 "order by store")).fetchall()
        assert [(r[1]) for r in rows] == ["kdp", "kobo"]
        kdp = rows[0]
        assert kdp[0] == "new"  # the most recently updated row is kept
        assert '"isbn"' in kdp[2] and '"cover"' in kdp[2]  # ticks from the dropped row are kept
        assert kdp[3] == "Ask about ISBN"
    db.reset_engine()
