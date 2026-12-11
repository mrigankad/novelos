"""The whole harness through its entry point: every suite on the stub, JSON and Markdown written."""

import json

import pytest

from scripts.eval import cli
from scripts.eval.suites import suite_names

ALL = ["continuity", "temporal_memory", "beat_adherence", "judge", "cost"]


def test_every_suite_is_registered():
    assert suite_names() == ALL


def test_all_suites_run_on_the_stub_through_the_cli(tmp_path, capsys):
    status = cli.main(["--suite", "all", "--provider", "stub", "--out", str(tmp_path)])
    assert status == 0
    (json_file,) = tmp_path.glob("*.json")
    (md_file,) = tmp_path.glob("*.md")
    run = json.loads(json_file.read_text(encoding="utf-8"))
    assert run["provider"] == "stub" and run["billing"] == "free"
    assert list(run["suites"]) == ALL
    for name, result in run["suites"].items():
        assert "error" not in result, (name, result.get("error"))
        assert result["summary"], name
    assert run["totals"]["cost_complete"] is True and run["totals"]["estimated_usd"] == 0.0
    text = md_file.read_text(encoding="utf-8")
    for name in ALL:
        assert f"## {name}" in text
    assert "wrote" in capsys.readouterr().out


def test_a_single_suite_can_be_chosen(tmp_path):
    assert cli.main(["--suite", "judge", "--provider", "stub", "--out", str(tmp_path)]) == 0
    run = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert list(run["suites"]) == ["judge"]


def test_unknown_suite_is_refused():
    with pytest.raises(SystemExit):
        cli.main(["--suite", "nope", "--provider", "stub", "--out", "unused"])
