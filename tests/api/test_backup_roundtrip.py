"""Backup round trip: a book touching every exported table comes back field by field.

Compared: every exported row, after mapping old ids to new ones (including ids embedded in
strings such as "message:<id>" and in action payloads). Timestamps are not compared, the
restored project's created/updated stamps are reset, and reader tokens are reissued.
Instance rows (connections, role defaults) are checked separately: a fresh instance gets them
without the secret; an instance that already has the key keeps its own row.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime

from sqlmodel import Session, select

from server.db import engine, init_db, reset_engine
from server.importer import backup
from server.importer.backup import build_backup, restore_backup
from server.models import Connection, RoleDefault
from server.models.agents import Agent, Memory, Message, Run, Thread
from server.models.audio_extra import AudioCast, AudioTrack, Pronunciation
from server.models.beta_extra import BetaComment, BetaProgress, BetaReader, BetaRound
from server.models.book import (
    Chapter,
    ChapterVersion,
    CodexEntry,
    CodexLink,
    ContinuityExemption,
    Media,
    PlotThread,
    Project,
)
from server.models.codex_extra import CodexProposal
from server.models.continuity_extra import EntityState, GuardianFinding
from server.models.judge_extra import VersionDecision
from server.models.publish_extra import MarketingAsset
from server.models.studio import (
    BookMetadata,
    CoverDesign,
    Release,
    ResearchSource,
    ResearchTask,
    VoiceProfile,
    VoiceSample,
)
from server.models.suggest_extra import Suggestion
from server.publish import media as store

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")

HEX16 = re.compile(r"[0-9a-f]{16}")
TIMESTAMP_KEYS = {"created_at", "updated_at", "last_recalled_at", "finished_at", "closes_at", "decided_at",
                  "invited_at", "last_seen_at"}


def seed_rich_book(s: Session, title: str = "Rich Book", *, instance_rows: bool = True) -> dict:
    """Seeds one row (at least) in every project-scoped table, plus instance rows and a run."""
    p = Project(title=title, author="A. Writer", genre="Literary", premise="Glass and salt",
                bible={"tone": "spare", "draft_candidates": 3}, target_words=80_000, status="revising",
                quiet_mode=False)
    s.add(p)
    s.flush()
    pid = p.id
    scribe = Agent(project_id=pid, role="scribe", name="Scribe", brief="plain", provider="anthropic",
                   model="m-1", temperature=0.4, use_voice_dna=False, autonomy="autopilot", enabled=False)
    editor = Agent(project_id=pid, role="editor", name="Editor", temperature=0.9)
    s.add_all([scribe, editor])
    s.flush()
    m_portrait, _ = store.store(s, pid, PNG, filename="iris.png", kind="portrait")
    m_cover, _ = store.store(s, pid, PNG + b"\x00", filename="cover.png", kind="cover")
    ch1 = Chapter(project_id=pid, number=1, title="One", text="Iris *ran*.", word_count=2, pov="Iris",
                  synopsis="Iris runs", beats=[{"beat": 1, "text": "run", "words": 300, "budget": 500}],
                  doc={"type": "doc", "content": [{"type": "paragraph"}]}, assigned_agent_id=scribe.id,
                  target_words=2500)
    ch2 = Chapter(project_id=pid, number=2, title="Two", text="The orchard.", status="revising",
                  assigned_agent_id=editor.id)
    s.add_all([ch1, ch2])
    s.flush()
    draft = ChapterVersion(chapter_id=ch1.id, kind="draft", text="Iris ran.", word_count=2,
                           produced_by=f"agent:{scribe.id}", model="m-1", note="first draft")
    s.add(draft)
    s.flush()
    cand = ChapterVersion(chapter_id=ch1.id, kind="candidate", text="Iris sprinted.", word_count=2,
                          produced_by=f"agent:{scribe.id}", note="alternate", draft_id=draft.id)
    snap = ChapterVersion(chapter_id=ch2.id, kind="snapshot", text="The orchard, snapped.", word_count=3,
                          produced_by="author", note="manual")
    s.add_all([cand, snap])
    s.flush()
    iris = CodexEntry(project_id=pid, kind="character", name="Iris", aliases=["I"], role="protagonist",
                      summary="Runner", facts={"eye_color": "grey"}, notes="secret-ish",
                      image_media_id=m_portrait.id, first_chapter=1, last_chapter=2)
    orchard = CodexEntry(project_id=pid, kind="location", name="Glass Orchard", facts={"status": "open"})
    s.add_all([iris, orchard])
    s.flush()
    link = CodexLink(project_id=pid, source_id=iris.id, target_id=orchard.id, label="lives in", since_chapter=1)
    s.add(link)
    s.add(PlotThread(project_id=pid, name="The flood", kind="mystery", status="open", priority=1,
                     planted_chapter=1, target_chapter=9, last_advanced_chapter=2, notes="slow burn"))
    s.add(ContinuityExemption(project_id=pid, finding_key="eye-colour-1", reason="intentional"))
    s.add(EntityState(project_id=pid, codex_entry_id=iris.id, state="lost", chapter=2, note="dropped the key"))
    s.add(GuardianFinding(project_id=pid, key="eye-colour", severity="error", kind="evidence_conflict",
                          message="Eye colour changes", chapter_a=1, chapter_b=2,
                          spans=[{"chapter": 1, "quote": "grey eyes"}, {"chapter": 2, "quote": "green eyes"}],
                          run_id="run-old-123"))
    s.flush()
    run = Run(project_id=pid, agent_id=scribe.id, task="draft", chapter=1, status="done", input={"a": 1},
              output={"b": 2}, provider="anthropic", model="m-1", tokens_in=10, tokens_out=20)
    s.add(run)
    s.flush()
    s.add(VersionDecision(project_id=pid, version_id=cand.id, chapter=1, agent_id=scribe.id,
                          judge_prefers="proposed", decision="accept", decided_at=datetime(2026, 1, 2, 3, 4)))
    old_fact = Memory(project_id=pid, agent_id=None, kind="fact", content="Iris has grey eyes.", chapter=1,
                      source="chapter:1", importance=0.7, pinned=True, valid_from_chapter=1, valid_to_chapter=3)
    s.add(old_fact)
    s.flush()
    thread = Thread(project_id=pid, title="Room, ch 1", chapter=1, kind="room")
    s.add(thread)
    s.flush()
    msg = Message(thread_id=thread.id, sender="author", recipients=[scribe.id, editor.id],
                  body="Make it sharper.", intent="proposal",
                  actions=[{"label": "Accept", "action": "accept", "version_id": cand.id}], run_id=run.id)
    msg2 = Message(thread_id=thread.id, sender=f"agent:{editor.id}", recipients=[], body="Done, see alt.",
                   intent="result", actions=[])
    s.add_all([msg, msg2])
    s.flush()
    s.add(Memory(project_id=pid, agent_id=scribe.id, kind="fact", content="Iris carries a lantern.", chapter=2,
                 source="retcon:" + old_fact.id, importance=0.6, valid_from_chapter=3))
    s.add(Memory(project_id=pid, agent_id=None, kind="reflection", content="The middle sags.", chapter=1,
                 source="reflection:chapter:1", importance=0.5))
    s.add(Memory(project_id=pid, agent_id=None, kind="preference", content="Iris never swears.", chapter=1,
                 source=f"message:{msg.id}", importance=0.8, pinned=True))
    task = ResearchTask(project_id=pid, question="How do glass trees grow?", chapter=1, status="done",
                        progress="finished", summary="Roughly like coral.")
    s.add(task)
    s.flush()
    s.add(Memory(project_id=pid, agent_id=None, kind="research", content="Coral grows slowly.", chapter=1,
                 source=f"research:{task.id}", importance=0.4))
    s.add(ResearchSource(task_id=task.id, url="https://example.org/coral", title="Coral", excerpt="slow",
                         note="cited", reliability=0.9, filed_to_codex_id=orchard.id))
    s.add(VoiceSample(project_id=pid, title="Old story", text="Short sentences. Then a long one.", word_count=6))
    s.add(VoiceProfile(project_id=pid, traits={"sentence_len": {"mean": 12}}, signature_moves=[{"example": "x"}],
                       never=["suddenly"], lift="experiment", style_guide="Plain.", words_analyzed=900))
    s.add(BookMetadata(project_id=pid, subtitle="A novel", series="Salt", series_number=2, keywords=["glass"],
                       bisac=["FIC000000"], isbn_ebook="978-0", language="en", price={"usd": 9},
                       comps=["Other book"]))
    s.add(CoverDesign(project_id=pid, format="ebook", front_media_id=m_cover.id, back_copy="Back",
                      spine_text="GLASS", colors={"bg": "#fff"}, layout={"grid": 2}, selected=True))
    s.add(Release(project_id=pid, store="kdp", status="ready", checklist={"isbn": True}, notes="soon"))
    s.add(MarketingAsset(project_id=pid, kind="blurb", content="Glass and salt.", model="m-1"))
    s.add(CodexProposal(project_id=pid, name="Marsh", kind="faction", summary="Marsh folk",
                        first_chapter=2, evidence="the marsh folk", status="dismissed"))
    s.add(Suggestion(project_id=pid, chapter=1, run_id=run.id, quote="Iris ran.", replacement="Iris ran hard.",
                     reason="rhythm", kind="tighten", status="open"))
    s.add(AudioCast(project_id=pid, codex_entry_id=iris.id, provider="azure", voice="Ava",
                    style_instructions="breathy"))
    s.add(Pronunciation(project_id=pid, term="Iris", say_as="EYE-ris"))
    audio_path = store.project_dir(pid) / "audio" / "chapter-001.mp3"
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    audio_path.write_bytes(b"ID3-chapter-one-audio")
    s.add(AudioTrack(project_id=pid, chapter=1, provider="azure", voice="Ava", duration_s=61.5,
                     size=21, path=str(audio_path), text_sha="abc123"))
    br = BetaRound(project_id=pid, name="Round 1", chapters=[1, 2], status="open")
    s.add(br)
    s.flush()
    token = f"tok-{uuid.uuid4().hex}"
    reader = BetaReader(round_id=br.id, name="Reader", email="r@example.org", token=token,
                        furthest_chapter=2, finished=False)
    s.add(reader)
    s.flush()
    s.add(BetaComment(round_id=br.id, reader_id=reader.id, chapter=1, quote="ran", from_offset=3, to_offset=6,
                      body="Love this", reaction="love"))
    s.add(BetaProgress(reader_id=reader.id, chapter=1, percent=75, seconds_read=340))
    if instance_rows:  # instance rows are unique per instance: seed them once
        s.add(Connection(provider="anthropic", api_key="sk-secret-123", is_default=True, default_model="m-1"))
        s.add(RoleDefault(role="scribe", provider="anthropic", model="m-1", temperature=0.5))
    s.commit()
    return {"pid": pid, "audio_path": str(audio_path), "reader_token": token}


def _book(s: Session, pid: str) -> dict:
    book = json.loads(_zip_book(build_backup(s, pid)))
    book.pop("exported_at", None)
    return book


def _zip_book(data: bytes) -> bytes:
    import io
    import zipfile
    return zipfile.ZipFile(io.BytesIO(data)).read(backup.BOOK_JSON)


def _norm(row: dict) -> str:
    kept = {k: v for k, v in row.items() if k not in TIMESTAMP_KEYS}
    return HEX16.sub("ID", json.dumps(kept, sort_keys=True))


def _remap(value, idmap: dict[str, str]):
    if isinstance(value, str):
        if value in idmap:
            return idmap[value]
        return HEX16.sub(lambda m: idmap.get(m.group(0), m.group(0)), value)
    if isinstance(value, list):
        return [_remap(v, idmap) for v in value]
    if isinstance(value, dict):
        return {k: _remap(v, idmap) for k, v in value.items()}
    return value


def assert_books_match(src: dict, dst: dict) -> dict[str, str]:
    """Pairs rows section by section (by content, ids masked), then compares every field."""
    assert set(src) - {"exported_at"} == set(dst) - {"exported_at"}
    idmap = {src["project"]["id"]: dst["project"]["id"]}
    pairs: dict[str, list[tuple[dict, dict]]] = {}
    for key, _m, _o in backup.TABLES:
        s_rows, d_rows = src.get(key) or [], dst.get(key) or []
        assert len(s_rows) == len(d_rows), f"{key}: {len(s_rows)} exported, {len(d_rows)} restored"
        s_sorted = sorted(s_rows, key=_norm)
        d_sorted = sorted(d_rows, key=_norm)
        for a, b in zip(s_sorted, d_sorted, strict=True):
            assert _norm(a) == _norm(b), f"{key}: content differs\n{a}\n{b}"
            if "id" in a:
                idmap[a["id"]] = b["id"]
        pairs[key] = list(zip(s_sorted, d_sorted, strict=True))
    compared = 0
    for key, _m, _o in backup.TABLES:
        if key in ("connections", "role_defaults"):
            continue  # instance rows: see test_instance_rows_*
        for a, b in pairs[key]:
            table = key
            for field, value in a.items():
                if field in TIMESTAMP_KEYS or field == "token":
                    continue
                if (table, field) in backup.EPHEMERAL_REFS:
                    assert b.get(field) in (None, ""), f"{key}.{field} should be cleared"
                    continue
                if key == "audio_tracks" and field == "path":
                    continue  # blank in both exports; the fresh-database test checks the restored file
                assert _remap(value, idmap) == b[field], f"{key}.{field}: {value!r} != {b[field]!r}"
                compared += 1
    assert compared > 200
    return idmap


def test_export_covers_every_column_of_every_table(client):
    with Session(engine()) as s:
        seed = seed_rich_book(s)
        book = _book(s, seed["pid"])
    for key, model, _owner in backup.TABLES:
        rows = book[key]
        assert rows, f"seed does not touch {key}"
        cols = set(model.__table__.columns.keys())
        omitted = backup.EXPORT_OMITTED.get(model.__table__.name, set())
        for row in rows:
            assert set(row) == cols - omitted, f"{key}: exported keys differ from columns"
    assert set(book["project"]) == set(Project.__table__.columns.keys())


def test_round_trip_into_fresh_database(client, monkeypatch, tmp_path):
    with Session(engine()) as s:
        seed = seed_rich_book(s)
        src = _book(s, seed["pid"])
        data = build_backup(s, seed["pid"])
        media_src = {m["id"]: store.file_path(s.get(Media, m["id"])).read_bytes()
                     for m in src["media"]}

    dst_dir = tmp_path / "fresh"
    monkeypatch.setenv("NOVEL_OS_DATA_DIR", str(dst_dir))
    monkeypatch.setenv("NOVEL_OS_DATABASE_URL", f"sqlite:///{(dst_dir / 'novel_os.db').as_posix()}")
    reset_engine()
    init_db()
    try:
        with Session(engine()) as s2:
            p = restore_backup(s2, data)
            new_pid = p.id
            dst = _book(s2, new_pid)
            # instance rows: the secret does not travel, and the default is kept
            conns = s2.exec(select(Connection)).all()
            assert [(c.provider, c.api_key, c.is_default) for c in conns] == [("anthropic", "", True)]
            assert [(r.role, r.provider) for r in s2.exec(select(RoleDefault)).all()] == [("scribe", "anthropic")]
            # the audio file travelled and is in the restored book's folder
            track = s2.exec(select(AudioTrack).where(AudioTrack.project_id == new_pid)).one()
            assert track.path.startswith(str(dst_dir)) and f"{new_pid}" in track.path
            with open(track.path, "rb") as fh:
                assert fh.read() == b"ID3-chapter-one-audio"
            # media bytes match
            for m in s2.exec(select(Media).where(Media.project_id == new_pid)).all():
                assert store.file_path(m).read_bytes() in media_src.values()
            run_rows = s2.exec(select(Run).where(Run.project_id == new_pid)).all()
            assert run_rows == []  # runs are ephemeral and never restored
        assert_books_match(src, dst)
    finally:
        monkeypatch.undo()
        reset_engine()


def test_round_trip_into_database_with_another_book(client):
    with Session(engine()) as s:
        seed = seed_rich_book(s)
        src = _book(s, seed["pid"])
        data = build_backup(s, seed["pid"])
        other = seed_rich_book(s, title="Another Book", instance_rows=False)
        other_before = _book(s, other["pid"])
        n_conn = len(s.exec(select(Connection)).all())
        n_roles = len(s.exec(select(RoleDefault)).all())

        restored = restore_backup(s, data)
        assert restored.id not in (seed["pid"], other["pid"])
        dst = _book(s, restored.id)
        assert_books_match(src, dst)

        # the other book is untouched and the instance rows are not duplicated
        assert _book(s, other["pid"]) == other_before
        assert len(s.exec(select(Connection)).all()) == n_conn
        assert len(s.exec(select(RoleDefault)).all()) == n_roles
        assert s.exec(select(Connection)).all()[0].api_key == "sk-secret-123"


def test_restored_reader_tokens_are_new(client):
    with Session(engine()) as s:
        seed = seed_rich_book(s)
        data = build_backup(s, seed["pid"])
        restored = restore_backup(s, data)
        reader = s.exec(select(BetaReader).join(BetaRound, BetaRound.id == BetaReader.round_id)
                        .where(BetaRound.project_id == restored.id)).one()
        assert reader.token != seed["reader_token"] and len(reader.token) >= 16
