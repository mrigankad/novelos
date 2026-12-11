"""Write one run as JSON (the full record) and Markdown (the tables a reader wants).

A suite returns {"summary": {...}, "columns": [...], "rows": [[...]], "notes": [...]}; the runner adds
"calls" and, on failure, "error". The Markdown shows each suite's summary and its table.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _fmt(v: Any) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".") if abs(v) < 1e6 else f"{v:.0f}"
    if isinstance(v, bool):
        return "yes" if v else "no"
    return str(v)


def _table(columns: list[str], rows: list[list[Any]]) -> str:
    if not columns:
        return ""
    lines = ["| " + " | ".join(columns) + " |", "|" + "|".join("---" for _ in columns) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(_fmt(c).replace("|", "/") for c in row) + " |")
    return "\n".join(lines)


def render_markdown(run: dict) -> str:
    head = [
        f"# Novel OS eval run {run['run_id']}",
        "",
        f"- provider: `{run['provider']}`",
        f"- model: `{run['model']}`",
        f"- billing: {run['billing']}",
        f"- started: {run['started_at']}",
    ]
    if run["provider"] == "stub":
        head += ["", "The stub provider is a deterministic smoke test. Its numbers say nothing about any model."]
    out = ["\n".join(head)]
    for name, res in run["suites"].items():
        out.append(f"## {name}")
        if res.get("error"):
            out.append(f"**Failed:** {res['error']}")
            continue
        for k, v in res.get("summary", {}).items():
            out.append(f"- {k}: {_fmt(v)}")
        calls = res.get("calls", {})
        out.append(f"- model calls: {calls.get('count', 0)} "
                   f"({calls.get('input_tokens', 0)} in / {calls.get('output_tokens', 0)} out tokens"
                   f"{', some estimated' if calls.get('estimated_calls') else ''})")
        out.append("")
        table = _table(res.get("columns", []), res.get("rows", []))
        if table:
            out.append(table)
            out.append("")
        for note in res.get("notes", []):
            out.append(f"> {note}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def write_run(out_dir: str | Path, run: dict) -> tuple[Path, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = run["run_id"]
    json_path = out / f"{stem}.json"
    md_path = out / f"{stem}.md"
    json_path.write_text(json.dumps(run, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(render_markdown(run), encoding="utf-8")
    return json_path, md_path
