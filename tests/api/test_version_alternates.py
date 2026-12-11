"""Best-of-N alternates in the version history: grouped under their draft, and choosable."""

from sqlmodel import Session, select

from server.db import engine
from server.models import Chapter, ChapterVersion

CURRENT = "The river drops overnight and the gate sticks."
DRAFT = "Iris finds the letter under the sink."
ALT = "Iris finds the letter, then reads it twice."


def seed(pid):
    """A chapter with its current text, one draft version and two alternates pointing at it."""
    with Session(engine()) as s:
        c = Chapter(project_id=pid, number=1, title="Bridge", text=CURRENT, word_count=len(CURRENT.split()))
        s.add(c)
        s.commit()
        draft = ChapterVersion(chapter_id=c.id, kind="draft", text=DRAFT, word_count=6, note="")
        s.add(draft)
        s.commit()
        for k in (1, 2):
            s.add(ChapterVersion(chapter_id=c.id, kind="candidate", text=f"{ALT} {k}", word_count=8,
                                 note=f"beat 1 alternate {k} of draft {draft.id}"))
        s.commit()
        return c.id, draft.id


def versions(client, pid):
    return client.get(f"/api/projects/{pid}/chapters/1/versions").json()


def test_alternates_carry_the_id_of_their_draft(client, project):
    pid = project["id"]
    _, draft_id = seed(pid)
    rows = versions(client, pid)
    alts = [v for v in rows if v["kind"] == "candidate"]
    assert len(alts) == 2
    assert all(v["draft_id"] == draft_id for v in alts)
    assert all(v["draft_id"] is None for v in rows if v["kind"] != "candidate")


def test_use_this_one_makes_the_alternate_current(client, project):
    pid = project["id"]
    seed(pid)
    alt = next(v for v in versions(client, pid) if v["kind"] == "candidate")
    r = client.post(f"/api/projects/{pid}/versions/{alt['id']}/use")
    assert r.status_code == 200
    assert r.json()["text"] == alt["text"]
    rows = versions(client, pid)
    newest = rows[0]
    assert newest["kind"] == "draft"
    assert newest["note"] == "chosen from alternates"
    assert newest["text"] == alt["text"]


def test_the_text_it_replaces_is_kept_as_a_snapshot(client, project):
    pid = project["id"]
    seed(pid)
    alt = next(v for v in versions(client, pid) if v["kind"] == "candidate")
    client.post(f"/api/projects/{pid}/versions/{alt['id']}/use")
    kept = [v for v in versions(client, pid) if v["text"] == CURRENT]
    assert kept and kept[0]["kind"] == "snapshot"


def test_only_alternates_can_be_chosen(client, project):
    pid = project["id"]
    seed(pid)
    draft = next(v for v in versions(client, pid) if v["kind"] == "draft")
    assert client.post(f"/api/projects/{pid}/versions/{draft['id']}/use").status_code == 400


def test_unknown_version_is_404(client, project):
    pid = project["id"]
    seed(pid)
    assert client.post(f"/api/projects/{pid}/versions/nope/use").status_code == 404


def test_a_version_of_another_project_is_404(client, project):
    seed(project["id"])
    alt = next(v for v in versions(client, project["id"]) if v["kind"] == "candidate")
    other = client.post("/api/projects", json={"title": "Other"}).json()
    assert client.post(f"/api/projects/{other['id']}/versions/{alt['id']}/use").status_code == 404


def test_the_chapter_text_changes_on_the_chapter(client, project):
    pid = project["id"]
    cid, _ = seed(pid)
    alt = next(v for v in versions(client, pid) if v["kind"] == "candidate")
    client.post(f"/api/projects/{pid}/versions/{alt['id']}/use")
    with Session(engine()) as s:
        assert s.get(Chapter, cid).text == alt["text"]
        assert len(s.exec(select(ChapterVersion).where(ChapterVersion.chapter_id == cid)).all()) == 5


def test_draft_id_column_wins_over_note(client, project):
    pid = project["id"]
    cid, draft_id = seed(pid)
    with Session(engine()) as s:
        s.add(ChapterVersion(chapter_id=cid, kind="candidate", text="x y", word_count=2,
                             note="renamed note with no reference", draft_id=draft_id))
        s.commit()
    alts = [v for v in versions(client, pid) if v["kind"] == "candidate"]
    assert len(alts) == 3 and all(v["draft_id"] == draft_id for v in alts)
