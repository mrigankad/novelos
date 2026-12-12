"""Whole-book backup (.novelos.zip) and restore as a new project.

The zip holds `book.json` (format_version 2) and `media/<old media id>.<ext>`.

Every table is classified in TABLE_CLASSES:
  project    belongs to one book: exported and restored, ids remapped.
  instance   machine-level settings (provider connections, role routing): exported without
             secrets, and on restore only added when the local instance lacks that key.
  ephemeral  runs, rendered audio and continuity scan caches (derived, rebuilt on
             demand): never exported. A test fails when a new table is added without a class.

Restore gives every row a fresh id and remaps every reference through one old->new map:
foreign keys, the string-encoded ids in `source`, `produced_by`, `sender`, action payloads
and `superseded_by`/`draft_id`. Restoring the same file twice yields independent books.
Reader tokens are not exported; restore issues new ones. Format 1 files still restore.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Any, cast

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, select

from ..config import settings
from ..models.agents import Agent, Memory, Message, Thread
from ..models.audio_extra import AudioCast, AudioTrack, Pronunciation
from ..models.base import new_id, now
from ..models.beta_extra import BetaComment, BetaProgress, BetaReader, BetaRound
from ..models.book import (
    Chapter,
    ChapterVersion,
    CodexEntry,
    CodexLink,
    ContinuityExemption,
    Media,
    PlotThread,
    Project,
)
from ..models.codex_extra import CodexProposal
from ..models.continuity_extra import EntityState, GuardianFinding
from ..models.judge_extra import VersionDecision
from ..models.publish_extra import MarketingAsset
from ..models.settings_extra import RoleDefault
from ..models.studio import (
    BookMetadata,
    Connection,
    CoverDesign,
    Release,
    ResearchSource,
    ResearchTask,
    VoiceProfile,
    VoiceSample,
)
from ..models.suggest_extra import Suggestion
from ..publish import media as store

FORMAT_VERSION = 2
SUPPORTED_FORMAT_VERSIONS = (1, 2)
BOOK_JSON = "book.json"

PROJECT, INSTANCE, EPHEMERAL = "project", "instance", "ephemeral"

# Every SQLModel table, by table name, with its class. tests/api/test_backup_tables.py fails
# when a table is added to server/models without an entry here.
TABLE_CLASSES: dict[str, str] = {
    "project": PROJECT,
    "agent": PROJECT,
    "memory": PROJECT,
    "thread": PROJECT,
    "message": PROJECT,
    "audiocast": PROJECT,
    "pronunciation": PROJECT,
    "betaround": PROJECT,
    "betareader": PROJECT,
    "betacomment": PROJECT,
    "betaprogress": PROJECT,
    "chapter": PROJECT,
    "chapterversion": PROJECT,
    "codexentry": PROJECT,
    "codexlink": PROJECT,
    "plotthread": PROJECT,
    "continuityexemption": PROJECT,
    "media": PROJECT,
    "codexproposal": PROJECT,
    "entitystate": PROJECT,
    "guardianfinding": PROJECT,
    "versiondecision": PROJECT,
    "marketingasset": PROJECT,
    "researchtask": PROJECT,
    "researchsource": PROJECT,
    "voicesample": PROJECT,
    "voiceprofile": PROJECT,
    "bookmetadata": PROJECT,
    "coverdesign": PROJECT,
    "release": PROJECT,
    "suggestion": PROJECT,
    "connection": INSTANCE,
    "roledefault": INSTANCE,
    "run": EPHEMERAL,
    "continuityscan": EPHEMERAL,
    "continuitycodexsnapshot": EPHEMERAL,
    "audiotrack": PROJECT,
}

Owner = str | tuple[str, str]  # "project" | "instance" | (parent key, fk column)

# Restore order: every table after the tables its foreign keys point at.
# (key in book.json, model, owner). Owner "project" selects by project_id, "instance" selects
# every row, and (parent, column) selects rows whose column points at a row exported under `parent`.
TABLES: list[tuple[str, Any, Owner]] = [
    ("agents", Agent, "project"),
    ("media", Media, "project"),
    ("chapters", Chapter, "project"),
    ("versions", ChapterVersion, ("chapters", "chapter_id")),
    ("codex", CodexEntry, "project"),
    ("codex_links", CodexLink, "project"),
    ("plot_threads", PlotThread, "project"),
    ("exemptions", ContinuityExemption, "project"),
    ("entity_states", EntityState, "project"),
    ("guardian_findings", GuardianFinding, "project"),
    ("version_decisions", VersionDecision, "project"),
    ("memories", Memory, "project"),
    ("threads", Thread, "project"),
    ("messages", Message, ("threads", "thread_id")),
    ("suggestions", Suggestion, "project"),
    ("voice_samples", VoiceSample, "project"),
    ("voice_profile", VoiceProfile, "project"),
    ("metadata", BookMetadata, "project"),
    ("covers", CoverDesign, "project"),
    ("releases", Release, "project"),
    ("marketing_assets", MarketingAsset, "project"),
    ("research_tasks", ResearchTask, "project"),
    ("research_sources", ResearchSource, ("research_tasks", "task_id")),
    ("codex_proposals", CodexProposal, "project"),
    ("audio_casts", AudioCast, "project"),
    ("pronunciations", Pronunciation, "project"),
    ("audio_tracks", AudioTrack, "project"),
    ("beta_rounds", BetaRound, "project"),
    ("beta_readers", BetaReader, ("beta_rounds", "round_id")),
    ("beta_comments", BetaComment, ("beta_rounds", "round_id")),
    ("beta_progress", BetaProgress, ("beta_readers", "reader_id")),
    ("connections", Connection, "instance"),
    ("role_defaults", RoleDefault, "instance"),
]

# Instance rows are added only when the local instance has no row with this key.
INSTANCE_UNIQUE = {"connection": "provider", "roledefault": "role"}
# Secrets and credentials that never leave the instance.
EXPORT_OMITTED = {"connection": {"api_key"}, "betareader": {"token"}}
# Run references: runs are never exported, so these point at nothing after restore.
EPHEMERAL_REFS = {("message", "run_id"), ("suggestion", "run_id"), ("guardianfinding", "run_id")}
# Media and audio are stored under settings().media_dir; the restore never trusts a path from the file.
MEDIA_SHA = re.compile(r"^[0-9a-f]{64}$")
AUDIO_SUFFIX = ".mp3"
# Strings that hold a row id after a prefix: "message:<id>", "agent:<id>", ...
_PREFIXED_ID = re.compile(r"^(message|research|codex|beta|retcon|agent):([^\s:]+)$")
_HEX_ID = re.compile(r"[0-9a-f]{16}")
# Zip-bomb and runaway-import limits. Sizes are checked against ZipInfo.file_size for an
# early refusal, then enforced on the bytes actually inflated, since headers can lie.
MAX_MEMBER_BYTES = 100 * 1024 * 1024       # one member (book.json or one media file)
MAX_TOTAL_BYTES = 1024 * 1024 * 1024       # everything inflated from one backup
MAX_ROWS_PER_TABLE = 50_000
MAX_ROWS_TOTAL = 200_000
_CHUNK = 64 * 1024


class RestoreError(ValueError):
    pass


class _Budget:
    """Running count of uncompressed bytes inflated from one backup."""

    def __init__(self) -> None:
        self.used = 0


def _read_member(z: zipfile.ZipFile, name: str, budget: _Budget) -> bytes:
    info = z.getinfo(name)
    if info.file_size > MAX_MEMBER_BYTES:
        raise RestoreError(f"{name} is too large to restore")
    if budget.used + info.file_size > MAX_TOTAL_BYTES:
        raise RestoreError("This backup is too large to restore")
    out = bytearray()
    with z.open(info) as f:
        while True:
            chunk = f.read(_CHUNK)
            if not chunk:
                break
            out += chunk
            budget.used += len(chunk)
            if len(out) > MAX_MEMBER_BYTES or budget.used > MAX_TOTAL_BYTES:
                raise RestoreError("This backup expands beyond the size limit")
    return bytes(out)


def _table(model: Any) -> Any:
    """The SQLAlchemy Table behind a SQLModel class. SQLModel's stubs do not declare __table__."""
    return model.__table__


def _export_row(tname: str, row: SQLModel) -> dict:
    d = row.model_dump(mode="json")
    for col in EXPORT_OMITTED.get(tname, ()):
        d.pop(col, None)
    for t, col in EPHEMERAL_REFS:
        if t == tname:
            d[col] = None
    if tname == "audiotrack":
        d["path"] = ""  # the audio file travels as audio/<track id>.mp3; the local path does not
    return d


def _rows(session: Session, project_id: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    ids: dict[str, list[str]] = {}
    for key, model, owner in TABLES:
        if owner == "project":
            q = select(model).where(model.project_id == project_id)
        elif owner == "instance":
            q = select(model)
        else:
            parent, col = cast(tuple[str, str], owner)
            q = select(model).where(getattr(model, col).in_(ids[parent]))
        rows = session.exec(q).all()
        ids[key] = [r.id for r in rows]
        out[key] = [_export_row(_table(model).name, r) for r in rows]
    return out


def build_backup(session: Session, project_id: str) -> bytes:
    p = session.get(Project, project_id)
    if p is None:
        raise ValueError("Project not found")
    book: dict[str, Any] = {"format_version": FORMAT_VERSION, "exported_at": now().isoformat(),
                            "project": p.model_dump(mode="json"), **_rows(session, project_id)}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(BOOK_JSON, json.dumps(book, ensure_ascii=False, indent=1))
        for m in session.exec(select(Media).where(Media.project_id == project_id)).all():
            path = store.file_path(m)
            if path.exists():
                z.write(path, f"media/{m.id}.{path.suffix.lstrip('.')}")
        for t in session.exec(select(AudioTrack).where(AudioTrack.project_id == project_id)).all():
            if t.path and Path(t.path).is_file():
                z.write(t.path, f"audio/{t.id}{AUDIO_SUFFIX}")
    return buf.getvalue()


def _fk_columns(model: type[SQLModel]) -> dict[str, tuple[str, bool]]:
    """{column: (target table, nullable)} for every foreign key on the model."""
    cols: dict[str, tuple[str, bool]] = {}
    for col in _table(model).columns:
        for fk in col.foreign_keys:
            cols[col.name] = (fk.column.table.name, bool(col.nullable))
    return cols


def _remap_text(value: str, idmap: dict[str, str]) -> str:
    m = _PREFIXED_ID.match(value or "")
    if m and m.group(2) in idmap:
        return f"{m.group(1)}:{idmap[m.group(2)]}"
    return value


def _remap_action(action: Any, idmap: dict[str, str]) -> Any:
    if isinstance(action, dict) and action.get("version_id") in idmap:
        return {**action, "version_id": idmap[action["version_id"]]}
    return action


def _remap_row(model: type[SQLModel], r: dict, old_pid: str, idmap: dict[str, str],
               kind_of: dict[str, str]) -> dict | None:
    """Turn one exported row into constructor data for the restored book, or None to drop it."""
    tname = _table(model).name
    cols = set(_table(model).columns.keys())
    out = {k: v for k, v in r.items() if k in cols}
    for col in EXPORT_OMITTED.get(tname, ()):
        out.pop(col, None)
    for t, col in EPHEMERAL_REFS:
        if t == tname:
            out.pop(col, None)
    if tname == "betareader":
        out["token"] = secrets.token_urlsafe(24)
    old = r.get("id")
    out["id"] = idmap[old] if old in idmap else new_id()

    for col, (target, nullable) in _fk_columns(model).items():
        v = out.get(col)
        if v is None:
            continue
        ok = v == old_pid if col == "project_id" else v in idmap and kind_of.get(v) == target
        if ok:
            out[col] = idmap[v] if col != "project_id" else idmap[old_pid]
        elif nullable:
            out[col] = None
        else:
            return None  # a required reference points at nothing in this backup: drop the row

    if tname == "memory":
        if out.get("source"):
            out["source"] = _remap_text(out["source"], idmap)
        sup = out.get("superseded_by")
        out["superseded_by"] = idmap.get(sup) if sup else None
    elif tname == "chapterversion":
        d = out.get("draft_id")
        out["draft_id"] = idmap.get(d) if d else None
        out["produced_by"] = _remap_text(out.get("produced_by") or "author", idmap)
    elif tname == "message":
        out["sender"] = _remap_text(out.get("sender") or "author", idmap)
        out["recipients"] = [idmap[x] for x in out.get("recipients") or [] if x in idmap]
        out["actions"] = [_remap_action(a, idmap) for a in out.get("actions") or []]
    elif tname == "versiondecision":
        out["agent_id"] = idmap.get(out.get("agent_id") or "", "")
    return out


def _staged_write(stage: Path, n: int, blob: bytes) -> Path:
    stage.mkdir(parents=True, exist_ok=True)
    p = stage / f"{n}.bin"
    p.write_bytes(blob)
    return p


def restore_backup(session: Session, data: bytes) -> Project:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise RestoreError("This isn't a Novel OS backup (.novelos.zip)") from e
    infos = z.infolist()
    if any(i.file_size > MAX_MEMBER_BYTES for i in infos):
        raise RestoreError("This backup contains a file that is too large to restore")
    if sum(i.file_size for i in infos) > MAX_TOTAL_BYTES:
        raise RestoreError("This backup is too large to restore")
    budget = _Budget()
    try:
        book = json.loads(_read_member(z, BOOK_JSON, budget))
    except (KeyError, json.JSONDecodeError, UnicodeDecodeError, zipfile.BadZipFile) as e:
        raise RestoreError("This isn't a Novel OS backup (.novelos.zip)") from e
    version = book.get("format_version") if isinstance(book, dict) else None
    if not isinstance(book, dict) or version not in SUPPORTED_FORMAT_VERSIONS:
        raise RestoreError(f"Unsupported backup format {version!r}")
    pjson = book.get("project")
    if not isinstance(pjson, dict) or not isinstance(pjson.get("id"), str) or not pjson["id"]:
        raise RestoreError("This backup has no valid project section")
    total_rows = 0
    for key, _model, _owner in TABLES:
        rows = book.get(key) or []
        if not isinstance(rows, list):
            raise RestoreError(f"Backup section {key!r} is malformed")
        if len(rows) > MAX_ROWS_PER_TABLE:
            raise RestoreError(f"Backup has too many {key} rows")
        total_rows += len(rows)
    if total_rows > MAX_ROWS_TOTAL:
        raise RestoreError("Backup has too many rows")
    media_files = {n.split("/", 1)[1].rsplit(".", 1)[0]: n for n in z.namelist()
                   if n.startswith("media/") and not n.endswith("/")}
    audio_files = {n.split("/", 1)[1].rsplit(".", 1)[0]: n for n in z.namelist()
                   if n.startswith("audio/") and not n.endswith("/")}

    # Pre-assign a new id to every row of every table, so references resolve whatever the order.
    old_pid = pjson["id"]
    idmap: dict[str, str] = {old_pid: new_id()}
    kind_of: dict[str, str] = {old_pid: "project"}
    for key, model, _owner in TABLES:
        tname = _table(model).name
        for r in book.get(key) or []:
            if not isinstance(r, dict):
                raise RestoreError(f"Backup section {key!r} is malformed")
            old = r.get("id")
            if old is None:
                continue
            if not isinstance(old, str) or not old:
                raise RestoreError(f"Backup section {key!r} has a malformed id")
            if old in idmap:
                raise RestoreError("This backup contains duplicate ids")
            idmap[old] = new_id()
            kind_of[old] = tname

    stage = settings().media_dir / f".restore-{uuid.uuid4().hex}"
    final_files: list[tuple[Path, Path]] = []  # (staged file, final path), moved after commit
    try:
        pdata = {k: v for k, v in pjson.items() if k in _table(Project).columns}
        pdata["id"] = idmap[old_pid]
        pdata["created_at"] = pdata["updated_at"] = now().isoformat()
        project = Project.model_validate(pdata)
        session.add(project)
        session.flush()

        n_blob = 0
        for key, model, _owner in TABLES:
            tname = _table(model).name
            for r in book.get(key) or []:
                row_data = _remap_row(model, r, old_pid, idmap, kind_of)
                if row_data is None:
                    continue
                if tname in INSTANCE_UNIQUE:
                    col = INSTANCE_UNIQUE[tname]
                    value = row_data.get(col, "")
                    if session.exec(select(model).where(getattr(model, col) == value)).first() is not None:
                        continue  # this instance already has its own row for that key
                    if tname == "connection" and row_data.get("is_default") and session.exec(
                            select(Connection).where(Connection.is_default == True)).first():  # noqa: E712
                        row_data["is_default"] = False
                if tname == "media":
                    sha = row_data.get("sha256")
                    if not isinstance(sha, str) or not MEDIA_SHA.match(sha):
                        raise RestoreError("Backup has a media row with an invalid sha256")
                    name = media_files.get(r.get("id"))
                    if name:
                        blob = _read_member(z, name, budget)
                        if hashlib.sha256(blob).hexdigest() != sha:
                            raise RestoreError("Backup media does not match its recorded sha256")
                        row = Media.model_validate(row_data)
                        n_blob += 1
                        final_files.append((_staged_write(stage, n_blob, blob), store.file_path(row)))
                        session.add(row)
                        continue
                if tname == "audiotrack":
                    name = audio_files.get(r.get("id"))
                    if not name:
                        continue  # a rendered track whose audio is missing: nothing to restore
                    blob = _read_member(z, name, budget)
                    final = settings().media_dir / row_data["project_id"] / "audio" / f"{row_data['id']}{AUDIO_SUFFIX}"
                    row_data["path"] = str(final)
                    n_blob += 1
                    final_files.append((_staged_write(stage, n_blob, blob), final))
                try:
                    row = model.model_validate(row_data)
                except (ValidationError, ValueError) as e:
                    raise RestoreError(f"Backup section {key!r} has a malformed row") from e
                session.add(row)
            session.flush()

        session.commit()
    except RestoreError:
        session.rollback()
        shutil.rmtree(stage, ignore_errors=True)
        raise
    except (TypeError, KeyError, AttributeError, ValueError, IndexError, IntegrityError) as e:
        session.rollback()
        shutil.rmtree(stage, ignore_errors=True)
        raise RestoreError("This backup is malformed and cannot be restored") from e
    except Exception:
        session.rollback()
        shutil.rmtree(stage, ignore_errors=True)
        raise

    try:
        for staged, final in final_files:
            final.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(staged), str(final))
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    session.refresh(project)
    return project
