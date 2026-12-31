"""Nearest-target suggestions for unresolved local $ref diagnostics."""

from __future__ import annotations

from toolschema_doctor import audit_tools, diff_schemas, load_tools_from_data


def _check_messages(ref: str, section: str = "$defs") -> list[str]:
    payload = {
        "tools": [
            {
                "name": "search",
                "description": "Search with a filter.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"filter": {"$ref": ref}},
                    section: {"UserFilter": {"type": "object"}},
                },
            }
        ]
    }
    tools, diags = load_tools_from_data(payload, source="tools.json")
    assert not diags
    report = audit_tools(tools, targets=("mcp",))
    return [d.message for d in report.diagnostics if d.code == "TSD008"]


def test_check_suggests_nearest_defs_target() -> None:
    messages = _check_messages("#/$defs/UsreFilter")
    assert messages == [
        "Unresolved internal $ref target '#/$defs/UsreFilter'; "
        "did you mean '#/$defs/UserFilter'?"
    ]


def test_check_suggests_nearest_definitions_target() -> None:
    messages = _check_messages("#/definitions/UsreFilter", section="definitions")
    assert messages and "did you mean '#/definitions/UserFilter'?" in messages[0]


def test_check_fabricates_no_suggestion_without_a_close_match() -> None:
    messages = _check_messages("#/$defs/Zebra")
    assert messages == ["Unresolved internal $ref target '#/$defs/Zebra'"]


def test_diff_suggests_nearest_target_in_tsd110() -> None:
    old = {"type": "object", "properties": {"filter": {"$ref": "#/$defs/UserFilter"}},
           "$defs": {"UserFilter": {"type": "object"}}}
    new = {"type": "object", "properties": {"filter": {"$ref": "#/$defs/UsreFilter"}},
           "$defs": {"UserFilter": {"type": "object"}}}
    changes = [c for c in diff_schemas(old, new) if c.code == "TSD110"]
    assert changes and "did you mean '#/$defs/UserFilter'?" in changes[0].message


def test_diff_fabricates_no_suggestion_without_a_close_match() -> None:
    old = {"type": "object", "properties": {"filter": {"$ref": "#/$defs/UserFilter"}},
           "$defs": {"UserFilter": {"type": "object"}}}
    new = {"type": "object", "properties": {"filter": {"$ref": "#/$defs/Zebra"}},
           "$defs": {"UserFilter": {"type": "object"}}}
    changes = [c for c in diff_schemas(old, new) if c.code == "TSD110"]
    assert changes and "did you mean" not in changes[0].message
