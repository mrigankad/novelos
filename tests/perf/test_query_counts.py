"""List endpoints issue a fixed number of SQL statements, however many chapters the book has.

Deterministic (counts statements, not time), so it runs in the default suite. A small book and
a book five times the size are seeded through the real app; each list endpoint must issue the
same number of statements for both, and that number must stay small. An N+1 pattern (one query
per chapter, per Codex entry or per memory) would fail this immediately.
"""

import pytest
from sqlalchemy import event

from scripts.perf import seeded_client

SMALL, LARGE = 0.1, 0.5  # 6 and 30 chapters
MAX_STATEMENTS = 8  # the real count is 2 to 6 per endpoint; anything near 30 is an N+1

# {pid} is the project id.
ENDPOINTS = [
    "/api/projects/{pid}/chapters",
    "/api/projects/{pid}/chapters/3/versions",
    "/api/projects/{pid}/codex",
    "/api/projects/{pid}/continuity",
    "/api/projects/{pid}/memory",
    "/api/projects",
]


def _statements(client, engine, url: str) -> int:
    seen: list[str] = []

    def before(conn, cursor, statement, params, context, executemany):  # noqa: ANN001
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", before)
    try:
        r = client.get(url)
        assert r.status_code == 200, (url, r.status_code, r.text[:200])
    finally:
        event.remove(engine, "before_cursor_execute", before)
    return len(seen)


@pytest.fixture(scope="module")
def counts(tmp_path_factory):
    from server import db

    out: dict[tuple[str, float], int] = {}
    for scale in (SMALL, LARGE):
        with seeded_client(tmp_path_factory.mktemp(f"q{str(scale).replace('.', '_')}"), scale=scale) as (client, info):
            engine = db.engine()
            for template in ENDPOINTS:
                url = template.format(pid=info.project_id)
                client.get(url)  # warm: connection pool and any lazy setup
                out[(template, scale)] = _statements(client, engine, url)
    return out


def test_project_list_statements_do_not_grow_with_projects(tmp_path):
    """The project list used to run one totals query per book. Eight extra books must not add any."""
    from server import db

    with seeded_client(tmp_path, scale=SMALL) as (client, info):
        engine = db.engine()
        one = _statements(client, engine, "/api/projects")
        for i in range(8):
            client.post("/api/projects", json={"title": f"Extra book {i}"})
        many = _statements(client, engine, "/api/projects")
        listed = {p["id"]: p for p in client.get("/api/projects").json()}
        detail = client.get(f"/api/projects/{info.project_id}").json()
    assert one == many, (one, many)
    assert listed[info.project_id]["word_count"] == detail["word_count"] > 0
    assert listed[info.project_id]["chapter_count"] == detail["chapter_count"] > 0
    assert listed[next(k for k in listed if k != info.project_id)]["chapter_count"] == 0


@pytest.mark.parametrize("template", ENDPOINTS)
def test_statement_count_does_not_grow_with_chapters(counts, template):
    assert counts[(template, SMALL)] == counts[(template, LARGE)], (template, counts)


@pytest.mark.parametrize("template", ENDPOINTS)
def test_statement_count_is_small(counts, template):
    assert counts[(template, LARGE)] <= MAX_STATEMENTS, (template, counts[(template, LARGE)])
