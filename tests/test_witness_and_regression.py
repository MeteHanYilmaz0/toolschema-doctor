"""Regression tests for counterexample witness synthesis, verification, and edge cases."""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from toolschema_doctor import (
    detect_conflicting_constraints,
    diff_schemas,
    explain_schema_diff,
    generate_witness_for_change,
    validate_schema_instance,
)
from toolschema_doctor.cli import main


def _write_tool(path: Path, name: str, schema: dict) -> Path:
    path.write_text(
        json.dumps({"name": name, "description": "Test tool.", "inputSchema": schema}),
        encoding="utf-8",
    )
    return path


def test_input_enum_removes_inr_generates_confirmed_witness(tmp_path: Path, capsys) -> None:
    old_s = {
        "type": "object",
        "properties": {"currency": {"type": "string", "enum": ["USD", "EUR", "INR"]}},
        "required": ["currency"],
    }
    new_s = {
        "type": "object",
        "properties": {"currency": {"type": "string", "enum": ["USD", "EUR"]}},
        "required": ["currency"],
    }
    old_file = _write_tool(tmp_path / "old.json", "charge", old_s)
    new_file = _write_tool(tmp_path / "new.json", "charge", new_s)

    rc = main(
        [
            "diff",
            str(old_file),
            str(new_file),
            "--direction",
            "input",
            "--explain",
            "--generate-witness",
            "--format",
            "json",
            "--targets",
            "mcp",
        ]
    )
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    explanations = payload["explanations"]
    enum_exp = next(e for e in explanations if e["path"] == "$.properties.currency.enum")
    assert enum_exp["classification"] == "breaking"
    assert enum_exp["direction"] == "input"
    assert enum_exp["reason"] == "Previously accepted value removed"
    assert enum_exp["witness"] == {"currency": "INR"}
    assert enum_exp["baseline_valid"] is True
    assert enum_exp["candidate_valid"] is False
    assert enum_exp["verification"] == "confirmed"
    assert Draft202012Validator(old_s).is_valid(enum_exp["witness"])
    assert not Draft202012Validator(new_s).is_valid(enum_exp["witness"])


def test_output_enum_adds_unknown_generates_confirmed_witness() -> None:
    old_s = {
        "type": "object",
        "properties": {"status": {"type": "string", "enum": ["OK", "ERR"]}},
        "required": ["status"],
    }
    new_s = {
        "type": "object",
        "properties": {"status": {"type": "string", "enum": ["OK", "ERR", "UNKNOWN"]}},
        "required": ["status"],
    }
    changes = diff_schemas(old_s, new_s, tool_name="status", direction="output")
    explanations = explain_schema_diff(old_s, new_s, changes, direction="output")
    assert len(explanations) == 1
    exp = explanations[0]
    assert exp.classification == "breaking"
    assert exp.direction == "output"
    assert exp.witness == {"status": "UNKNOWN"}
    assert exp.baseline_valid is False
    assert exp.candidate_valid is True
    assert exp.verification == "confirmed"
    assert not Draft202012Validator(old_s).is_valid(exp.witness)
    assert Draft202012Validator(new_s).is_valid(exp.witness)


def test_reordered_properties_are_compatible() -> None:
    s1 = {
        "type": "object",
        "properties": {
            "amount": {"type": "integer", "minimum": 1},
            "currency": {"type": "string", "enum": ["USD", "INR"]},
        },
        "required": ["amount", "currency"],
    }
    s2 = {
        "type": "object",
        "properties": {
            "currency": {"type": "string", "enum": ["USD", "INR"]},
            "amount": {"type": "integer", "minimum": 1},
        },
        "required": ["currency", "amount"],
    }
    assert diff_schemas(s1, s2, direction="input") == []
    assert diff_schemas(s1, s2, direction="output") == []


def test_equivalent_recursive_schemas_compatible_and_deep_inconclusive() -> None:
    node_schema = {
        "$defs": {
            "Tree": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "next": {"$ref": "#/$defs/Tree"},
                },
                "required": ["id"],
            }
        },
        "$ref": "#/$defs/Tree",
    }
    assert diff_schemas(node_schema, node_schema, direction="input") == []
    deep_changes = diff_schemas(node_schema, node_schema, direction="input", max_depth=0)
    assert deep_changes == [] or all(c.code == "TSD110" for c in deep_changes)


def test_boolean_true_vs_integer_one_are_distinct_types() -> None:
    old_s = {"type": "object", "properties": {"flag": {"enum": [True]}}, "required": ["flag"]}
    new_s = {"type": "object", "properties": {"flag": {"enum": [1]}}, "required": ["flag"]}
    assert validate_schema_instance(old_s, {"flag": True}) is True
    assert validate_schema_instance(old_s, {"flag": 1}) is False
    assert validate_schema_instance(new_s, {"flag": 1}) is True
    assert validate_schema_instance(new_s, {"flag": True}) is False

    changes = diff_schemas(old_s, new_s, tool_name="flag_tool", direction="input")
    explanations = explain_schema_diff(old_s, new_s, changes, direction="input")
    assert any(
        e.verification == "confirmed" and e.witness == {"flag": True} for e in explanations
    )


def test_numeric_one_and_one_point_zero_are_equivalent() -> None:
    old_s = {"type": "object", "properties": {"ratio": {"enum": [1]}}, "required": ["ratio"]}
    new_s = {"type": "object", "properties": {"ratio": {"enum": [1.0]}}, "required": ["ratio"]}
    assert diff_schemas(old_s, new_s, direction="input") == []
    assert diff_schemas(old_s, new_s, direction="output") == []
    assert validate_schema_instance(old_s, {"ratio": 1.0}) is True
    assert validate_schema_instance(new_s, {"ratio": 1}) is True


def test_conflicting_nested_constraints_are_explicitly_diagnosed() -> None:
    old_s = {
        "type": "object",
        "properties": {
            "range": {"type": "integer", "minimum": 10, "maximum": 5},
            "tag": {"type": "string", "minLength": 8, "maxLength": 3},
        },
        "required": ["range"],
    }
    new_s = {
        "type": "object",
        "properties": {
            "range": {"type": "integer", "minimum": 12, "maximum": 5},
            "tag": {"type": "string", "minLength": 8, "maxLength": 3},
        },
        "required": ["range"],
    }
    conflicts = detect_conflicting_constraints(old_s)
    assert any("minimum" in msg and "maximum" in msg for msg in conflicts)
    assert any("minLength" in msg and "maxLength" in msg for msg in conflicts)

    changes = diff_schemas(old_s, new_s, tool_name="bad_bounds", direction="input")
    explanations = explain_schema_diff(old_s, new_s, changes, direction="input")
    assert explanations
    assert all(e.verification == "unproven" for e in explanations)
    assert all(e.classification == "inconclusive" for e in explanations)
    assert any("Conflicting constraints" in e.reason for e in explanations)


def test_witness_budget_exhaustion_preserves_structural_finding(tmp_path: Path, capsys) -> None:
    old_s = {
        "type": "object",
        "properties": {"currency": {"type": "string", "enum": ["USD", "EUR", "INR"]}},
        "required": ["currency"],
    }
    new_s = {
        "type": "object",
        "properties": {"currency": {"type": "string", "enum": ["USD", "EUR"]}},
        "required": ["currency"],
    }
    old_file = _write_tool(tmp_path / "old.json", "pay", old_s)
    new_file = _write_tool(tmp_path / "new.json", "pay", new_s)

    rc = main(
        [
            "diff",
            str(old_file),
            str(new_file),
            "--direction",
            "input",
            "--generate-witness",
            "--witness-budget",
            "0",
            "--format",
            "json",
            "--targets",
            "mcp",
        ]
    )
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert any(c["code"] == "TSD105" and c["severity"] == "breaking" for c in payload["changes"])
    exp = next(e for e in payload["explanations"] if e["path"] == "$.properties.currency.enum")
    assert exp["classification"] == "inconclusive"
    assert exp["reason"] == "Counterexample search exhausted its budget"
    assert exp["witness"] is None
    assert exp["verification"] == "unproven"


def test_unsupported_schema_vocabulary_is_inconclusive(tmp_path: Path, capsys) -> None:
    old_s = {"type": "object", "properties": {"cfg": {"oneOf": [{"type": "string"}]}}}
    new_s = {"type": "object", "properties": {"cfg": {"oneOf": [{"type": "integer"}]}}}
    old_file = _write_tool(tmp_path / "old.json", "cfg_tool", old_s)
    new_file = _write_tool(tmp_path / "new.json", "cfg_tool", new_s)

    rc = main(
        [
            "diff",
            str(old_file),
            str(new_file),
            "--on-inconclusive",
            "fail",
            "--explain",
            "--generate-witness",
            "--format",
            "json",
            "--targets",
            "mcp",
        ]
    )
    assert rc == 3
    payload = json.loads(capsys.readouterr().out)
    exp = next(e for e in payload["explanations"] if e["code"] == "TSD110")
    assert exp["classification"] == "inconclusive"
    assert exp["witness"] is None
    assert exp["verification"] == "unproven"


def test_repeated_witness_search_with_identical_seed_is_reproducible() -> None:
    old_s = {
        "type": "object",
        "properties": {
            "count": {"type": "integer", "minimum": 1, "maximum": 100},
            "code": {"type": "string", "minLength": 2, "maxLength": 10},
        },
        "required": ["count"],
    }
    new_s = {
        "type": "object",
        "properties": {
            "count": {"type": "integer", "minimum": 10, "maximum": 50},
            "code": {"type": "string", "pattern": "^[0-9]+$"},
        },
        "required": ["count"],
    }
    changes = diff_schemas(old_s, new_s, tool_name="repro", direction="input")
    run1 = [e.to_dict() for e in explain_schema_diff(old_s, new_s, changes, seed=1337)]
    run2 = [e.to_dict() for e in explain_schema_diff(old_s, new_s, changes, seed=1337)]
    assert json.dumps(run1, sort_keys=True) == json.dumps(run2, sort_keys=True)
    assert all(e["verification"] == "confirmed" for e in run1)


def test_markdown_and_text_formats_include_witness_section(tmp_path: Path, capsys) -> None:
    old_s = {
        "type": "object",
        "properties": {"currency": {"type": "string", "enum": ["USD", "INR"]}},
    }
    new_s = {"type": "object", "properties": {"currency": {"type": "string", "enum": ["USD"]}}}
    old_file = _write_tool(tmp_path / "old.json", "charge", old_s)
    new_file = _write_tool(tmp_path / "new.json", "charge", new_s)

    for fmt, marker in (
        ("text", "Witness verification:"),
        ("markdown", "### Witness verification"),
    ):
        rc = main(
            [
                "diff",
                str(old_file),
                str(new_file),
                "--generate-witness",
                "--format",
                fmt,
                "--targets",
                "mcp",
            ]
        )
        assert rc == 1
        out = capsys.readouterr().out
        assert marker in out
        assert "confirmed" in out
        assert "INR" in out


def test_timeout_zero_returns_unproven_without_dropping_change() -> None:
    old_s = {"type": "object", "properties": {"n": {"type": "integer"}}}
    new_s = {"type": "object", "properties": {"n": {"type": "string"}}}
    change = diff_schemas(old_s, new_s, tool_name="t", direction="input")[0]
    res = generate_witness_for_change(old_s, new_s, change, timeout_seconds=0.0)
    assert res.verification == "unproven"
    assert res.witness is None
    assert res.classification == "inconclusive"
