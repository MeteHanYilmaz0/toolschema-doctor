from __future__ import annotations

import json
from pathlib import Path

import pytest

from toolschema_doctor.cli import main


def _write_pair(tmp_path: Path, old_schema: dict, new_schema: dict) -> list[str]:
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    for path, schema in ((old, old_schema), (new, new_schema)):
        path.write_text(
            json.dumps({"name": "read", "inputSchema": schema}),
            encoding="utf-8",
        )
    return ["diff", str(old), str(new)]


@pytest.mark.parametrize("direction,expected_exit", [("input", 0), ("output", 1)])
def test_markdown_matches_diff_summary_and_exit_policy(
    tmp_path: Path, capsys, direction: str, expected_exit: int
) -> None:
    old = {"type": "object", "properties": {"amount": {"type": "integer"}}}
    new = {"type": "object", "properties": {"amount": {"type": "number"}}}
    args = _write_pair(tmp_path, old, new) + ["--direction", direction]

    assert main([*args, "--format", "json"]) == expected_exit
    report = json.loads(capsys.readouterr().out)
    assert main([*args, "--format", "markdown"]) == expected_exit
    out = capsys.readouterr()
    summary = report["summary"]
    delta = summary["token_delta"]
    sign = "+" if delta > 0 else ""
    assert not out.err
    assert f"## toolschema-doctor diff ({direction})" in out.out
    assert f"| Tools | {summary['baseline_tools']} | {summary['candidate_tools']} |" in out.out
    assert (
        f"| Tokens | {summary['baseline_tokens']} | {summary['candidate_tokens']} | "
        f"{sign}{delta} |"
    ) in out.out
    assert f"{summary['breaking']} breaking" in out.out
    assert f"{summary['warnings']} warning(s)" in out.out
    assert f"{summary['inconclusive']} inconclusive" in out.out
    for change in report["changes"]:
        assert f"| {change['severity']} | {change['code']} | read |" in out.out


def test_markdown_clean_result_has_no_change_table(tmp_path: Path, capsys) -> None:
    schema = {"type": "object", "properties": {}}
    args = _write_pair(tmp_path, schema, schema)
    assert main([*args, "--format", "markdown"]) == 0
    out = capsys.readouterr().out
    assert "0 breaking, 0 warning(s), 0 inconclusive" in out
    assert "PASS: No contract regressions detected." in out
    assert "| Severity | Code |" not in out

    # Markdown is a diff-only option; default diff text output is unchanged.
    assert main(args) == 0
    text = capsys.readouterr().out
    assert text.startswith("toolschema-doctor diff (input):")


def test_markdown_preserves_inconclusive_and_strict_exit_codes(tmp_path: Path, capsys) -> None:
    old = {"type": "object", "properties": {}, "allOf": [{"type": "object"}]}
    new = {"type": "object", "properties": {}, "oneOf": [{"type": "object"}]}
    args = _write_pair(tmp_path, old, new) + ["--format", "markdown", "--targets", "mcp"]
    for options, expected in (
        ([], 0),
        (["--strict"], 1),
        (["--on-inconclusive", "fail"], 3),
        (["--strict", "--on-inconclusive", "pass"], 0),
    ):
        assert main([*args, *options]) == expected
        out = capsys.readouterr().out
        assert "TSD110" in out
        assert "1 inconclusive" in out


def test_markdown_escapes_schema_markup_inside_table_cells(tmp_path: Path, capsys) -> None:
    prop = "x|[link](https://example.com)\n<em>_text_`"
    old = {"type": "object", "properties": {prop: {"type": "string"}}}
    new = {"type": "object", "properties": {}}
    args = _write_pair(tmp_path, old, new)
    assert main([*args, "--format", "markdown"]) == 1
    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if "TSD102" in line)
    assert line.count("|") == 6
    assert "x&#124;&#91;link&#93;" in line
    assert "&lt;em&gt;&#95;text&#95;&#96;" in line
    assert "<em>" not in out
