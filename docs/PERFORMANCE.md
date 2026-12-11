# Performance

How fast the hot API paths are on a big book, how that is measured, and what changed.

## The benchmark

`scripts/perf.py` seeds a temporary database through the real Alembic migrations, then times
each path through the FastAPI `TestClient` (one warm-up call, then the median of 5 runs):

- 60 chapters, about 150k words of generated prose (deterministic)
- three versions per chapter, plus two best-of-N alternates per chapter
- 2,000 memory facts, 150 of them retconned (old row closed, `superseded_by` set)
- 300 Codex entries, entity state history on about a third of the characters and items
- 15 plot threads, 30 Guardian findings, a writers' room thread with 500 messages

```
python scripts/perf.py                  # full scale, prints the table
python scripts/perf.py --scale 0.2      # quick run
python scripts/perf.py --json out.json  # also write the numbers
```

The budgets are the ones the studio has to meet on a laptop:

| Path | Budget |
|---|---|
| Memory recall for a chapter (`POST /memory/recall`) | 200 ms |
| Lists: chapters, chapter versions, Codex, continuity findings | 100 ms |
| Context pack for a draft (`agents/context.build`) | 500 ms |
| Project open / overview (`GET /projects/{id}`) | 150 ms |

`tests/perf/test_budgets.py` runs the same paths on a smaller seed (scale 0.2) and asserts twice
each budget. It is marked `perf` and skipped unless `NOVEL_OS_PERF=1`:

```
NOVEL_OS_PERF=1 python -m pytest -o addopts="" tests/perf -m perf
```

`tests/perf/test_query_counts.py` is deterministic and runs in the default suite. It counts SQL
statements through a SQLAlchemy event: each list endpoint must issue the same number of statements
on a 6-chapter book and a 30-chapter book, the count must stay small, and the project list must
not grow with the number of projects.

## Results

Full scale, one run each, on the same laptop. Timings on a shared laptop move by tens of percent
between runs (an earlier run of the new code measured memory recall at 78 ms while other work was
running), so read the sub-100 ms rows as "within budget", not as a measured speed-up.

| Path | Before (ms) | After (ms) | Budget (ms) | Status |
|---|---:|---:|---:|---|
| Memory recall, ch 30 | 22.0 | 35.9 | 200 | ok |
| Chapter list | 15.6 | 12.8 | 100 | ok |
| Chapter versions, ch 30 | 6.1 | 8.5 | 100 | ok |
| Codex list | 24.8 | 32.8 | 100 | ok |
| Continuity findings (warm) | **23,555.7** | **48.7** | 100 | ok |
| Continuity findings (no saved scans) | 23,555.7 | 869.0 | 100 | see below: first check of a book ever scanned |
| Context pack, draft ch 30 | 78.0 | 78.7 | 500 | ok |
| Project open / overview | 4.4 | 3.6 | 150 | ok |

Before the change, continuity had no cache, so its cold and warm numbers were the same.

Continuity cold start, after the scan results were persisted (`ContinuityScan` and
`ContinuityCodexSnapshot`, migration `b7d3e91a5c20`). Same seed, full scale, quiet machine:

| Continuity check | Median ms | Notes |
|---|---:|---|
| Warm (memo holds every chapter) | 58.3 | the same path as before |
| After a restart, nothing changed | 54.9 | memo empty, saved scans read from the database; target under 200 ms |
| No saved scans (never checked) | 869.0 | full scan, then saves every chapter; the same cost as the old cold scan |

The benchmark's "after restart" row clears the in-process memo and reads the saved scans. Its
"no saved scans" row also deletes them first. Earlier in the same session, with a concurrent test
run on the laptop, the warm row read 115 ms. That run is not used here.

SQL statements per list endpoint (after; identical at 6 and 30 chapters):

| Endpoint | Statements |
|---|---:|
| `GET /projects/{id}/chapters` | 3 |
| `GET /projects/{id}/chapters/{n}/versions` | 2 |
| `GET /projects/{id}/codex` | 2 |
| `GET /projects/{id}/continuity` | 7 |
| `GET /projects/{id}/memory` | 2 |
| `GET /projects` | 3, whatever the number of books |

## What was slow, and what changed

**Continuity findings (the only path that was over budget).** `cProfile` showed the time was
spent in `continuity.infer_states` and `all_findings`. Each Codex entry's regex was run against
every sentence of every chapter, about 2 million regex calls per request, and the appearance
check repeated the same scan. The fixes, in `server/services/continuity.py`:

- `_Mentions` is an exact prefilter. An entry can only match a text if one of its names is a
  casefolded substring of the text and that name's longest word is one of the text's tokens. Only
  entries that pass both checks run the original pattern. `tests/perf/test_mentions.py` checks
  that it returns the same entries as running every pattern, on punctuation, Unicode and
  shared-word names and on generated text.
- The state cue for a sentence is computed once per kind, not once per entry.
- The chapter scan (which entries a chapter names, and the state cues it implies) is memoised by
  a content hash of the chapter text, its number and the Codex names. Editing a chapter rescans
  that chapter only. The cache is bounded (4,096 chapter scans) and process-local. A hit cannot be
  stale, because the key includes the text.
- The same scans are persisted (`ContinuityScan`, one row per chapter, text hash and Codex
  signature; `ContinuityCodexSnapshot`, the Codex inputs behind each signature). After a restart,
  a missing memo entry is read from the database. A Codex change rescans only the chapters that
  contain an old or new name of an entry that changed (checked against the snapshot the scan was
  made under). Chapters that name nothing changed are reused. Both tables are ephemeral in
  backups: they are derived, so they are never exported.

Output was checked against the original module at three book sizes and several chapter cuts:
findings, state reports and raw state timelines were identical.

**Chapter list.** `GET /chapters` loaded every chapter's full text and editor document only to
drop them. It now defers both columns. The response is unchanged.

**Project list.** `GET /projects` ran one totals query per book. It now runs one grouped query for
all of them (`_totals` in `server/routers/projects.py`). Output is unchanged.

**Indexes (migration `a9d2e6b41f07_perf_indexes`, revises `f3a1c7d2b9e4`).** Four composite
indexes, with stable names, matching the models:

- `ix_chapterversion_chapter_created` on `(chapter_id, created_at)`
- `ix_memory_project_rank` on `(project_id, pinned, importance, created_at)`
- `ix_codexentry_project_kind_name` on `(project_id, kind, name)`
- `ix_message_thread_created` on `(thread_id, created_at)`

The planner uses each of them for its query. At this size the timing difference is inside the
noise, so they are insurance for books that grow past this seed (for example long writers'-room
threads), not a measured gain here.

**Not changed, and why.** Memory recall spends its time scoring up to 500 candidates in Python
(BM25-lite, importance, recency), not in SQL, so an index would not help. The context pack is
recall plus a few small lookups and is well inside its budget.

## Still open

- **A book that has never been checked** still costs about 870 ms on the first check, because
  every chapter is scanned once and saved. After that, restarts and Codex renames only rescan the
  chapters that changed or that name a renamed entry (see below).
- Timings are single-machine numbers. The budget tests use a 2x slack for that reason.
