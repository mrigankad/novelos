"""Shared pytest setup: put the `core` package dir on sys.path, and give tests a fresh database.

The core modules import each other by top-level name (e.g. `from llm_client import ...`),
so we add `core/` to the path rather than importing it as a package.

Database: SQLite under each test's tmp_path by default. Set NOVEL_OS_TEST_DATABASE_URL to a
PostgreSQL URL (e.g. postgresql+psycopg://postgres:postgres@localhost:5432/novel_os_test) and
the same tests run against Postgres, each in its own schema that is dropped afterwards.
"""

import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

CORE = Path(__file__).resolve().parent.parent / "core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

PG_TEST_URL_ENV = "NOVEL_OS_TEST_DATABASE_URL"


@pytest.fixture
def job_pool(monkeypatch):
    """Background jobs of this test only. It is drained before the test's database goes away: a job
    still reading while the schema is dropped deadlocks on Postgres."""
    from server import jobs

    pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="novel-os-test")
    monkeypatch.setattr(jobs, "_pool", pool)
    yield lambda: pool.shutdown(wait=True, cancel_futures=True)
    pool.shutdown(wait=True, cancel_futures=True)


@pytest.fixture
def isolated_database(tmp_path, monkeypatch, job_pool):
    """Point Novel OS at a database that no other test can see.

    Yields the schema name on Postgres, None on SQLite. Callers still call
    server.db.reset_engine() after changing settings.
    """
    monkeypatch.setenv("NOVEL_OS_DATA_DIR", str(tmp_path))
    base = os.environ.get(PG_TEST_URL_ENV)
    if not base:
        monkeypatch.delenv("NOVEL_OS_DATABASE_URL", raising=False)
        yield None
        job_pool()
        return

    schema = f"novelos_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    # libpq options set search_path for every connection, so Alembic, create_all and
    # the app all land in (and inspect) this schema only.
    url = make_url(base).update_query_dict({"options": f"-c search_path={schema}"})
    monkeypatch.setenv("NOVEL_OS_DATABASE_URL", url.render_as_string(hide_password=False))
    try:
        yield schema
    finally:
        from server import db

        job_pool()
        db.reset_engine()  # disposes pooled connections so the DROP does not wait on them
        with admin.connect() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()
