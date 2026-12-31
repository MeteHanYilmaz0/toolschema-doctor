"""Tests for extended JSON Schema constraints, --on-inconclusive policy, and migrate command."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from toolschema_doctor import diff_schemas, load_tools_from_data
from toolschema_doctor.cli import main
from toolschema_doctor.migrate import _validate_value, analyze_migration


def test_extended_constraints_input_and_output_directions() -> None:
    # pattern narrowed/changed on input, relaxed on output
    p_str = {"type": "string", "pattern": "^[0-9]+$"}
    assert any(
        c.code == "TSD105" and c.json_path == "$.pattern"
        for c in diff_schemas({"type": "string"}, p_str, direction="input")
    )
    assert diff_schemas(p_str, {"type": "string"}, direction="input") == []
    assert any(
        c.code == "TSD105" and c.json_path == "$.pattern"
        for c in diff_schemas(p_str, {"type": "string"}, direction="output")
    )

    # multipleOf: multiples of 10 -> multiples of 5 is widening on input, breaking on output
    m10 = {"type": "integer", "multipleOf": 10}
    m5 = {"type": "integer", "multipleOf": 5}
    assert diff_schemas(m10, m5, direction="input") == []
    assert any(
        c.code == "TSD105" and c.json_path == "$.multipleOf"
        for c in diff_schemas(m5, m10, direction="input")
    )
    assert any(
        c.code == "TSD105" and c.json_path == "$.multipleOf"
        for c in diff_schemas(m10, m5, direction="output")
    )
    # decimal multipleOf precision (0.5 -> 0.1 compatible on input)
    assert (
        diff_schemas(
            {"type": "number", "multipleOf": 0.5},
            {"type": "number", "multipleOf": 0.1},
            direction="input",
        )
        == []
    )

    # const (including bool vs int distinction)
    assert any(
        c.code == "TSD105" and c.json_path == "$.const"
        for c in diff_schemas({"const": "v1"}, {"const": "v2"}, direction="input")
    )
    assert any(
        c.code == "TSD105" and c.json_path == "$.const"
        for c in diff_schemas({"const": 1}, {"const": True}, direction="input")
    )
    assert diff_schemas({"const": "v1"}, {"type": "string"}, direction="input") == []
    assert any(
        c.code == "TSD105" and c.json_path == "$.const"
        for c in diff_schemas({"const": "v1"}, {"type": "string"}, direction="output")
    )

    # uniqueItems
    u_arr = {"type": "array", "uniqueItems": True}
    assert any(
        c.code == "TSD105" and c.json_path == "$.uniqueItems"
        for c in diff_schemas({"type": "array"}, u_arr, direction="input")
    )
    assert any(
        c.code == "TSD105" and c.json_path == "$.uniqueItems"
        for c in diff_schemas(u_arr, {"type": "array"}, direction="output")
    )

    # dependentRequired
    old_dep = {
        "type": "object",
        "properties": {"card": {"type": "string"}, "cvv": {"type": "string"}},
    }
    new_dep = {
        "type": "object",
        "properties": {"card": {"type": "string"}, "cvv": {"type": "string"}},
        "dependentRequired": {"card": ["cvv"]},
    }
    assert any(
        c.code == "TSD103" and c.json_path == "$.dependentRequired.card"
        for c in diff_schemas(old_dep, new_dep, direction="input")
    )
    assert any(
        c.code == "TSD103" and c.json_path == "$.dependentRequired.card"
        for c in diff_schemas(new_dep, old_dep, direction="output")
    )


def test_schema_valued_additional_properties_input_and_output() -> None:
    open_obj = {"type": "object", "properties": {"id": {"type": "string"}}}
    str_ap = {
        "type": "object",
        "properties": {"id": {"type": "string"}},
        "additionalProperties": {"type": "string", "minLength": 2},
    }
    tight_str_ap = {
        "type": "object",
        "properties": {"id": {"type": "string"}},
        "additionalProperties": {"type": "string", "minLength": 5},
    }

    assert any(
        c.code == "TSD105" and c.json_path == "$.additionalProperties"
        for c in diff_schemas(open_obj, str_ap, direction="input")
    )
    nested = diff_schemas(str_ap, tight_str_ap, direction="input")
    assert any(
        c.code == "TSD105" and c.json_path == "$.additionalProperties.minLength"
        for c in nested
    )
    assert any(
        c.code == "TSD105" and c.json_path == "$.additionalProperties"
        for c in diff_schemas(str_ap, open_obj, direction="output")
    )


def test_diff_on_inconclusive_policy_and_exit_code_3(tmp_path: Path, capsys) -> None:
    v1 = tmp_path / "v1.json"
    v2 = tmp_path / "v2.json"
    v1.write_text(
        json.dumps(
            {
                "name": "deploy",
                "description": "Deploy environment",
                "parameters": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "target": {
                            "oneOf": [{"type": "string"}, {"type": "integer"}],
                            "description": "target",
                        }
                    },
                    "required": ["target"],
                },
            }
        ),
        encoding="utf-8",
    )
    v2.write_text(
        json.dumps(
            {
                "name": "deploy",
                "description": "Deploy environment",
                "parameters": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "target": {
                            "oneOf": [{"type": "string"}],
                            "description": "target",
                        }
                    },
                    "required": ["target"],
                },
            }
        ),
        encoding="utf-8",
    )

    rc_warn = main(["diff", str(v1), str(v2), "--direction", "input"])
    _ = capsys.readouterr()
    assert rc_warn == 0

    rc_strict_pass = main(["diff", str(v1), str(v2), "--strict", "--on-inconclusive", "pass"])
    _ = capsys.readouterr()
    assert rc_strict_pass == 0

    rc_fail = main(["diff", str(v1), str(v2), "--on-inconclusive", "fail"])
    _ = capsys.readouterr()
    assert rc_fail == 3


def test_migrate_command_and_historical_trace_replay(tmp_path: Path, capsys) -> None:
    tools_file = tmp_path / "tools.json"
    traces_file = tmp_path / "traces.json"
    out_bundle = tmp_path / "migrated_openai.json"
    out_html = tmp_path / "migration.html"

    tools_payload = {
        "tools": [
            {
                "name": "search_products",
                "description": "Search store catalog items by query.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search term"},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "empty_meta",
                "description": "Metadata endpoint with empty object schema.",
                "input_schema": {
                    "type": "object",
                    "properties": {},
                },
            },
        ]
    }
    tools_file.write_text(json.dumps(tools_payload), encoding="utf-8")

    # Extra field fails openai-strict additionalProperties: false.
    traces_payload = [
        {"tool_name": "search_products", "arguments": {"query": "laptop"}},
        {"tool_name": "search_products", "arguments": {"query": "shoes", "debug_tag": "extra"}},
    ]
    traces_file.write_text(json.dumps(traces_payload), encoding="utf-8")

    tools, _ = load_tools_from_data(tools_payload, source="tools.json")
    mig = analyze_migration(
        tools,
        from_provider="anthropic",
        to_provider="openai",
        historical_calls=traces_payload,
    )
    by_name = {t.tool_name: t for t in mig.tools}
    assert by_name["search_products"].historical_summary == "1/2"
    assert by_name["search_products"].status == "Breaking"

    rc = main([
        "migrate",
        "--from", "anthropic",
        "--to", "gemini",
        "--tools", str(tools_file),
        "--format", "json",
        "-o", str(out_bundle),
        "--html", str(out_html),
    ])
    out = json.loads(capsys.readouterr().out)
    assert rc == 1  # empty_meta has empty properties object unsupported by Gemini (TSD007)
    assert out["target_provider"] == "gemini"
    assert out_bundle.exists()
    assert out_html.exists()


@pytest.mark.parametrize(
    ("schema", "value"),
    [
        # Matching anyOf must not bypass minLength.
        (
            {
                "anyOf": [
                    {"type": "string"},
                    {"type": "integer"},
                ],
                "minLength": 5,
            },
            "abc",
        ),
        # JSON Boolean true is different from numeric 1.
        (
            {"const": True},
            1,
        ),
        # JSON Boolean false is different from numeric 0.
        (
            {"enum": [False]},
            0,
        ),
        # JSON Boolean true is different from numeric 1 in enum.
        (
            {"enum": [True]},
            1,
        ),
    ],
)
def test_invalid_values_are_rejected(schema: dict, value: object) -> None:
    errors = _validate_value(value, schema)
    assert errors, f"Expected validation failure for {value!r} against {schema!r}"


def test_anyof_sibling_constraints_accept_valid_values() -> None:
    schema = {
        "anyOf": [{"type": "string"}, {"type": "integer"}],
        "minLength": 5,
    }
    assert _validate_value("abcdef", schema) == []
    assert _validate_value(42, schema) == []
    assert _validate_value(True, {"const": True}) == []
    assert _validate_value(False, {"enum": [False]}) == []
    assert _validate_value(1.0, {"const": 1}) == []


def test_openai_to_gemini_migration_example(capsys) -> None:
    examples = Path(__file__).resolve().parents[1] / "examples"
    argv = [
        "migrate",
        "--from", "openai",
        "--to", "gemini",
        "--tools", str(examples / "migration-openai-tools.json"),
        "--traces", str(examples / "migration-traces.json"),
    ]
    assert main([*argv, "--format", "json"]) == 1
    tools = {t["tool_name"]: t for t in json.loads(capsys.readouterr().out)["tools"]}

    # Compatible: valid for Gemini as written, and every past call still fits.
    assert tools["track_order"]["status"] == "Compatible"
    assert tools["track_order"]["historical_compatible"] == 2

    # Breaking: Gemini rejects an object schema without properties.
    assert tools["list_warehouses"]["status"] == "Breaking"
    assert any("TSD007" in error for error in tools["list_warehouses"]["target_errors"])

    # Breaking: one past call sent the amount as text.
    assert tools["refund_order"]["status"] == "Breaking"
    assert tools["refund_order"]["historical_compatible"] == 1
    assert "$.amount_cents" in tools["refund_order"]["sample_call_failures"][0]

    # Estimates follow the schema text: Gemini drops additionalProperties and strict.
    for tool in tools.values():
        assert tool["from_tokens"] > tool["to_tokens"] > 10

    assert main(argv) == 1
    text = capsys.readouterr().out
    assert "track_order" in text and "Compatible" in text and "Breaking" in text
