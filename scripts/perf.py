"""Performance harness: seed a large synthetic book, then time the hot API paths.

Seeds a temporary SQLite database (through the real Alembic migrations) with a
deterministic book: 60 chapters of generated prose (~150k words), three versions
per chapter plus best-of-N alternates, 2,000 memory facts with retcon history,
300 Codex entries, entity states, plot threads, Guardian findings and 500 thread
messages. Then times each path through the FastAPI TestClient (median of 5 runs,
after one warm-up call) and compares it with the budgets below.

    python scripts/perf.py                  # full scale
    python scripts/perf.py --scale 0.2      # quick run, 20% of every count
    python scripts/perf.py --json out.json  # also write the numbers as JSON

The same seeder and timers back tests/perf/test_budgets.py at a smaller scale.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import statistics
import sys
import tempfile
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Budgets in milliseconds (median). Lists share one budget; overview and context packs have their own.
BUDGETS_MS = {
    "memory_recall": 200.0,
    "chapter_list": 100.0,
    "chapter_versions": 100.0,
    "codex_list": 100.0,
    "continuity_findings": 100.0,
    "context_pack": 500.0,
    "project_overview": 150.0,
}
LABELS = {
    "memory_recall": "memory recall (ch 30)",
    "chapter_list": "chapter list",
    "chapter_versions": "chapter versions (ch 30)",
    "codex_list": "codex list",
    "continuity_findings": "continuity findings",
    "context_pack": "context pack (draft, ch 30)",
    "project_overview": "project open / overview",
}

FULL_CHAPTERS = 60
FULL_WORDS_PER_CHAPTER = 2_500
FULL_FACTS = 2_000
FULL_RETCONS = 150
FULL_CODEX = 300
FULL_MESSAGES = 500
FULL_THREADS = 15

_VOCAB = (
    "orchard frost river lantern ledger harbour winter letter stone window candle grain market "
    "silver rope engine signal archive mountain quiet ember harvest bell gate road shadow ink "
    "north tide garden storm kettle ferry map thread wagon salt copper field barn gravel ash "
    "hollow brass bridge chimney cellar hymn meadow orchid pantry raven scythe timber velvet "
    "wharf yarn anchor beacon cinder dune fable glass hearth ivory juniper kiln lattice marrow "
    "nettle oak parcel quill rafter sable thimble umber vellum willow yew zephyr"
).split()
_FUNCTION = "the a of and to in was had with on for at from that as it but not they she he his her".split()
_FIRST = ("Iris Tomas Mara Edda Joss Hale Nell Corin Rhea Sable Wren Aldo Bryn Calla Dara Emil Fenn "
          "Greta Hollis Ivo Juno Kestrel Lark Milo Noor Oren Pia Quinn Rafe Senna Teo Ulla Vance").split()
_LAST = ("Vale Reed Marsh Ashby Corran Halloway Thorne Brisk Lowe Penhale Dunmore Garrow Holt Ives Kell "
         "Mercer Northcott Oakes Pryor Quarrie Rook Sayer Tenney Umber Voss Whitlow Yarrow Zell").split()
_PLACE = ("Hale Marsh Ember Coldwater Ashford Gull Haven Briar Stonefield Lantern Hollow Millbrook Northgate").split()
_THING = "pendant ledger compass key lantern letter ring knife map cloak harp deed seal bell".split()
_AGENTS = (("architect", "Architect"), ("scribe", "Scribe"), ("editor", "Editor"),
           ("guardian", "Guardian"), ("curator", "Curator"), ("researcher", "Researcher"))


@dataclass
class Seeded:
    project_id: str
    agent_id: str
    thread_id: str
    chapters: int
    words: int
    facts: int
    codex: int


def _sentence(rng: random.Random, names: list[str]) -> str:
    parts = []
    for _ in range(rng.randint(7, 20)):
        if names and rng.random() < 0.08:
            parts.append(rng.choice(names))
        elif rng.random() < 0.35:
            parts.append(rng.choice(_FUNCTION))
        else:
            parts.append(rng.choice(_VOCAB))
    s = " ".join(parts)
    return s[0].upper() + s[1:] + rng.choice([".", ".", ".", "!", "?"])


def _paragraphs(rng: random.Random, names: list[str], words: int) -> list[str]:
    out, count = [], 0
    while count < words:
        sents = [_sentence(rng, names) for _ in range(rng.randint(4, 7))]
        out.append(" ".join(sents))
        count += sum(len(s.split()) for s in sents)
    return out


def _codex_plan(rng: random.Random, n: int) -> list[tuple[str, str]]:
    """(kind, name) pairs with unique names, deterministic for a given rng."""
    pool = [f"{f} {l}" for f in _FIRST for l in _LAST]
    rng.shuffle(pool)
    out: list[tuple[str, str]] = []
    for i in range(n):
        r = rng.random()
        if r < 0.40:
            name = pool[i] if i < len(pool) else f"{pool[i % len(pool)]} {i}"
            out.append(("character", name))
        elif r < 0.65:
            out.append(("item", f"The {rng.choice(_THING).title()} of {rng.choice(_PLACE)} {i}"))
        elif r < 0.85:
            out.append(("location", f"{rng.choice(_PLACE)} {i}"))
        elif r < 0.95:
            out.append(("lore", f"Old Custom {i}"))
        else:
            out.append(("faction", f"The Guild of {rng.choice(_PLACE)} {i}"))
    return out


def seed(session, scale: float = 1.0, rng_seed: int = 1234) -> Seeded:
    """Fill an empty, migrated database. Every count is multiplied by `scale`."""
    from server.models import (
        Agent,
        Chapter,
        ChapterVersion,
        CodexEntry,
        EntityState,
        GuardianFinding,
        Memory,
        Message,
        PlotThread,
        Project,
        Thread,
    )
    from server.models.base import now
    from server.services import book as svc

    rng = random.Random(rng_seed)
    n_ch = max(5, round(FULL_CHAPTERS * scale))
    words_per = max(200, round(FULL_WORDS_PER_CHAPTER))
    n_facts = max(20, round(FULL_FACTS * scale))
    n_retcons = max(2, round(FULL_RETCONS * scale))
    n_codex = max(10, round(FULL_CODEX * scale))
    n_msgs = max(10, round(FULL_MESSAGES * scale))
    n_threads = max(2, round(FULL_THREADS * scale))
    t0 = now()

    project = Project(title="Perf Book: The Long Orchard", author="Perf", genre="Literary",
                      premise="A family orchard, a frost, and the people who did not leave.",
                      bible={"tone": "measured", "pov": "close third", "tense": "past",
                             "setting": "north orchard"}, target_words=n_ch * words_per,
                      status="drafting")
    session.add(project)
    session.flush()
    pid = project.id

    agents = [Agent(project_id=pid, role=role, name=name, brief="", autonomy="ask") for role, name in _AGENTS]
    session.add_all(agents)
    session.flush()
    scribe = next(a for a in agents if a.role == "scribe")

    # Codex first, so chapter prose can mention real entries.
    plan = _codex_plan(rng, n_codex)
    entries: list[CodexEntry] = []
    for i, (kind, name) in enumerate(plan):
        facts = {"eye_color": rng.choice(["grey", "green", "brown"]), "home": rng.choice(_PLACE)}
        if kind == "character" and i % 37 == 0:
            facts["status"] = "dead"
            facts["died_chapter"] = str(min(n_ch, 40))
        entries.append(CodexEntry(project_id=pid, kind=kind, name=name,
                                  aliases=[name.split()[0]] if kind == "character" else [],
                                  role=rng.choice(["protagonist", "supporting", "minor", ""]) if kind == "character" else "",
                                  summary=" ".join(_sentence(rng, []) for _ in range(2)), facts=facts,
                                  first_chapter=rng.randint(1, n_ch), last_chapter=None))
    session.add_all(entries)
    session.flush()
    names = [e.name for e in entries if e.kind in ("character", "item", "location")][:120]

    # Chapters: prose, a doc tree mirroring the text (so full rows are heavy, as in real use), versions.
    total_words = 0
    versions: list[ChapterVersion] = []
    chapters: list[Chapter] = []
    for number in range(1, n_ch + 1):
        crng = random.Random(rng_seed * 1000 + number)
        mention = crng.sample(names, k=min(12, len(names)))
        paras = _paragraphs(crng, mention, words_per)
        if number == 40 and entries:
            dead = next((e.name for e in entries if e.facts.get("status") == "dead"), mention[0])
            paras.append(f"{dead} died quietly before dawn, and the orchard kept its silence.")
        if number == 20 and entries:
            paras.append(f"The {crng.choice(_THING)} was lost in the flood, and nobody found it again.")
        text = "\n\n".join(paras)
        wc = svc.word_count(text)
        total_words += wc
        doc = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": p}]}
                                          for p in paras]}
        ch = Chapter(project_id=pid, number=number, title=f"Chapter {number}", act=1 + number // 21,
                     pov="Iris" if number % 2 else "Tomas", status="drafted" if number < n_ch else "drafting",
                     synopsis=_sentence(crng, mention), beats=[{"text": _sentence(crng, mention), "words": 400}
                                                              for _ in range(3)],
                     text=text, doc=doc, word_count=wc, target_words=words_per,
                     assigned_agent_id=scribe.id if number % 3 else None, updated_at=t0)
        chapters.append(ch)
    session.add_all(chapters)
    session.flush()

    for ch in chapters:
        base = ch.text
        # Three versions per chapter: the first draft, an earlier snapshot, and the latest snapshot.
        vtexts = [base[: len(base) // 2], base[: int(len(base) * 0.8)], base]
        for k, vt in enumerate(vtexts):
            versions.append(ChapterVersion(chapter_id=ch.id, kind="draft" if k == 0 else "snapshot", text=vt,
                                           word_count=svc.word_count(vt), produced_by="author",
                                           note=f"version {k + 1}", created_at=t0 - timedelta(hours=10 - k)))
        # Two best-of-N alternates, one linked by draft_id and one only by its note (older rows).
        for a in (1, 2):
            alt = base[: int(len(base) * (0.9 + 0.05 * a))]
            link = versions[-1].id
            versions.append(ChapterVersion(chapter_id=ch.id, kind="candidate", text=alt,
                                           word_count=svc.word_count(alt), produced_by="agent:" + scribe.id,
                                           note=f"alternate {a} of draft {link}" if a == 2 else f"alternate {a}",
                                           draft_id=link if a == 1 else None,
                                           created_at=t0 - timedelta(hours=a)))
    session.add_all(versions)
    session.flush()

    # Memory: n_facts rows. The last n_retcons base rows are superseded by replacement rows.
    base_count = n_facts - n_retcons
    memories: list[Memory] = []
    for i in range(base_count):
        mrng = random.Random(rng_seed * 7919 + i)
        r = mrng.random()
        kind = "decision" if r < 0.05 else "preference" if r < 0.08 else mrng.choice(
            ["fact", "fact", "fact", "episode", "summary", "style", "research"])
        ch_no = mrng.randint(1, n_ch)
        memories.append(Memory(project_id=pid, agent_id=None if mrng.random() < 0.7 else scribe.id, kind=kind,
                               content=_sentence(mrng, names), chapter=ch_no,
                               source=f"chapter:{ch_no}", importance=round(mrng.random(), 3),
                               pinned=mrng.random() < 0.01,
                               created_at=t0 - timedelta(hours=mrng.randint(0, 24 * 30)),
                               valid_from_chapter=ch_no))
    session.add_all(memories)
    session.flush()
    for j in range(n_retcons):
        old = memories[base_count - n_retcons + j]
        cut = min(n_ch, (old.valid_from_chapter or 1) + 1 + j % 10)
        new = Memory(project_id=pid, agent_id=old.agent_id, kind=old.kind,
                     content=_sentence(random.Random(rng_seed + j), names), chapter=cut,
                     source=f"retcon:{old.id}", importance=old.importance, pinned=old.pinned,
                     created_at=t0 - timedelta(hours=j), valid_from_chapter=cut)
        session.add(new)
        session.flush()
        old.valid_to_chapter = cut
        old.superseded_by = new.id
        session.add(old)

    # Entity state history on roughly a third of the characters and items.
    states = []
    for e in entries:
        if e.kind in ("character", "item") and rng.random() < 0.35:
            at = rng.randint(5, max(5, n_ch - 3))
            states.append(EntityState(project_id=pid, codex_entry_id=e.id,
                                      state="lost" if e.kind == "item" else "absent", chapter=at,
                                      note="seeded"))
            states.append(EntityState(project_id=pid, codex_entry_id=e.id, state="active", chapter=at + 2,
                                      note="returned"))
    session.add_all(states)

    threads = [PlotThread(project_id=pid, name=f"Thread {i}", kind=rng.choice(["main", "subplot", "mystery"]),
                          status="open", priority=rng.randint(1, 3), planted_chapter=rng.randint(1, n_ch),
                          last_advanced_chapter=rng.randint(max(1, n_ch - 10), n_ch),
                          target_chapter=n_ch + 5 if i % 5 == 0 else None)
               for i in range(n_threads)]
    session.add_all(threads)

    findings = [GuardianFinding(project_id=pid, key=f"evidence:{i}", severity="warning",
                                kind="evidence_conflict", message=f"Conflict {i}",
                                chapter_a=max(1, i % n_ch), chapter_b=max(1, (i % n_ch) + 1),
                                spans=[{"chapter": 1, "quote": names[0] if names else "x"}])
                for i in range(min(30, n_ch))]
    session.add_all(findings)

    thread = Thread(project_id=pid, title="Writers' room", chapter=30, kind="room")
    session.add(thread)
    session.flush()
    msgs = [Message(thread_id=thread.id, sender="author" if i % 2 == 0 else f"agent:{scribe.id}",
                    recipients=[], body=_sentence(random.Random(rng_seed + i), names) * 2, intent="note")
            for i in range(n_msgs)]
    session.add_all(msgs)
    session.commit()
    return Seeded(project_id=pid, agent_id=scribe.id, thread_id=thread.id, chapters=n_ch,
                  words=total_words, facts=n_facts, codex=n_codex)


def median_ms(fn: Callable[[], object], runs: int = 5) -> float:
    """Warm once, then the median of `runs` timed calls, in milliseconds."""
    fn()
    samples = []
    for _ in range(runs):
        t = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t) * 1000.0)
    return statistics.median(samples)


def _query_for(seeded: Seeded, session) -> str:
    from sqlmodel import select

    from server.models import Chapter
    ch = session.exec(select(Chapter).where(
        Chapter.project_id == seeded.project_id, Chapter.number == 30)).first()
    return ch.synopsis if ch else "the orchard frost"


@contextmanager
def seeded_client(data_dir: str | Path, scale: float = 1.0):
    """A TestClient on the real app, over a freshly migrated and seeded database in data_dir.

    Yields (client, Seeded). Environment and the engine are restored on exit.
    """
    base = Path(data_dir)
    base.mkdir(parents=True, exist_ok=True)
    keys = ("NOVEL_OS_DATA_DIR", "NOVEL_OS_LOCAL_ONLY", "NOVEL_OS_PASSWORD", "NOVEL_OS_DATABASE_URL",
            "NOVEL_OS_NO_EMBED")
    before = {k: os.environ.get(k) for k in keys}
    os.environ["NOVEL_OS_DATA_DIR"] = str(base)
    os.environ["NOVEL_OS_LOCAL_ONLY"] = "0"
    os.environ.pop("NOVEL_OS_PASSWORD", None)
    os.environ.pop("NOVEL_OS_DATABASE_URL", None)
    os.environ["NOVEL_OS_NO_EMBED"] = "1"
    from fastapi.testclient import TestClient
    from sqlmodel import Session

    from server import db
    from server.db import init_db
    from server.main import create_app

    try:
        db.reset_engine()
        init_db()
        with Session(db.engine()) as s:
            info = seed(s, scale=scale)
        with TestClient(create_app()) as client:
            yield client, info
    finally:
        # Release the SQLite file so the temp directory can be removed (Windows keeps open files locked).
        if getattr(db, "_engine", None) is not None:
            db._engine.dispose()
        db.reset_engine()
        for k, v in before.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def bench(scale: float = 1.0, runs: int = 5, data_dir: str | None = None) -> dict:
    """Seed a fresh database (in data_dir, or a temp dir) and time every path.

    Returns {"rows": [{"key", "label", "ms", "budget_ms", "ok"}], "seed": {...}, "setup_s": float}.
    """
    from sqlmodel import Session, select

    from server import db
    from server.agents import context as ctx
    from server.models import Agent

    own_dir = data_dir is None
    base = Path(data_dir or tempfile.mkdtemp(prefix="novelos-perf-"))
    try:
        t0 = time.perf_counter()
        with seeded_client(base, scale=scale) as (client, info):
            setup_s = time.perf_counter() - t0
            pid, n = info.project_id, info.chapters
            mid_chapter = min(30, n)
            with Session(db.engine()) as s:
                query = _query_for(info, s)

            def ctx_pack():
                with Session(db.engine()) as sess:
                    a = sess.get(Agent, info.agent_id)
                    return ctx.build(sess, pid, a, "draft", mid_chapter, instruction="Continue the orchard scene.")

            def get(path: str):
                return lambda: _ok(client.get(path))

            calls: dict[str, Callable] = {
                "memory_recall": lambda: _ok(client.post(
                    f"/api/projects/{pid}/memory/recall",
                    json={"query": query, "chapter": mid_chapter, "k": 12})),
                "chapter_list": get(f"/api/projects/{pid}/chapters"),
                "chapter_versions": get(f"/api/projects/{pid}/chapters/{mid_chapter}/versions"),
                "codex_list": get(f"/api/projects/{pid}/codex"),
                "continuity_findings": get(f"/api/projects/{pid}/continuity"),
                "context_pack": ctx_pack,
                "project_overview": get(f"/api/projects/{pid}"),
            }
            rows = []
            for key in BUDGETS_MS:
                ms = median_ms(calls[key], runs=runs)
                rows.append({"key": key, "label": LABELS[key], "ms": round(ms, 2),
                             "budget_ms": BUDGETS_MS[key], "ok": ms <= BUDGETS_MS[key]})
            # Continuity, cold, two ways. Informational, not budgeted.
            #   restart: the process memo is empty but the saved scans are in the database (what the
            #            first check after a restart costs when nothing changed).
            #   scratch: no saved scans and no memo (a book that has never been checked).
            from sqlmodel import Session as _Session

            from server.models import ContinuityCodexSnapshot, ContinuityScan
            from server.services import continuity as cont

            def continuity_restart():
                cont._SCAN_CACHE.clear()
                return calls["continuity_findings"]()

            def continuity_scratch():
                with _Session(db.engine()) as sess:
                    for model in (ContinuityScan, ContinuityCodexSnapshot):
                        for row in sess.exec(select(model).where(model.project_id == pid)).all():
                            sess.delete(row)
                    sess.commit()
                cont._SCAN_CACHE.clear()
                return calls["continuity_findings"]()

            ms = median_ms(continuity_restart, runs=max(1, min(runs, 3)))
            rows.append({"key": "continuity_restart", "label": "continuity findings (after restart)",
                         "ms": round(ms, 2), "budget_ms": None, "ok": None})
            ms = median_ms(continuity_scratch, runs=max(1, min(runs, 3)))
            rows.append({"key": "continuity_scratch", "label": "continuity findings (no saved scans)",
                         "ms": round(ms, 2), "budget_ms": None, "ok": None})
        return {"rows": rows, "seed": {"chapters": info.chapters, "words": info.words, "facts": info.facts,
                                        "codex": info.codex}, "setup_s": round(setup_s, 2)}
    finally:
        if own_dir:
            shutil.rmtree(base, ignore_errors=True)


def _ok(r):
    assert r.status_code == 200, (r.status_code, r.text[:200])
    return r


def format_table(result: dict) -> str:
    lines = [f"{'operation':<32}{'median ms':>11}{'budget ms':>11}  status"]
    for r in result["rows"]:
        if r["budget_ms"] is None:
            lines.append(f"{r['label']:<32}{r['ms']:>11.1f}{'-':>11}  info")
        else:
            lines.append(f"{r['label']:<32}{r['ms']:>11.1f}{r['budget_ms']:>11.0f}  {'ok' if r['ok'] else 'OVER'}")
    s = result["seed"]
    lines.append(f"seed: {s['chapters']} chapters, {s['words']:,} words, {s['facts']:,} memories, "
                 f"{s['codex']} codex entries (setup {result['setup_s']} s)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--scale", type=float, default=1.0, help="1.0 = 60 chapters, 150k words, 2,000 memories")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--json", type=str, default="", help="also write the result to this path")
    args = ap.parse_args(argv)
    result = bench(scale=args.scale, runs=args.runs)
    print(format_table(result))
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0 if all(r["ok"] is not False for r in result["rows"]) else 1


if __name__ == "__main__":
    sys.exit(main())
