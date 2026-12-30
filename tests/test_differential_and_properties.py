"""Deterministic property-based & differential soundness checks for diff_schemas."""

from __future__ import annotations

import copy
import random
import re
from typing import Any

from toolschema_doctor import diff_schemas
from toolschema_doctor._diff_rules import _json_equal


def _matches_type(instance: Any, json_type: str) -> bool:
    if json_type == "string":
        return isinstance(instance, str)
    if json_type == "integer":
        return isinstance(instance, int) and not isinstance(instance, bool)
    if json_type == "number":
        return isinstance(instance, int | float) and not isinstance(instance, bool)
    if json_type == "boolean":
        return isinstance(instance, bool)
    if json_type == "array":
        return isinstance(instance, list)
    if json_type == "object":
        return isinstance(instance, dict)
    if json_type == "null":
        return instance is None
    return False


def _validate_instance(instance: Any, schema: dict[str, Any]) -> bool:
    """Reference validator for supported JSON Schema subset (differential oracle)."""
    if "anyOf" in schema:
        return any(_validate_instance(instance, opt) for opt in schema["anyOf"])

    expected_type = schema.get("type")
    if expected_type is not None:
        types = [expected_type] if isinstance(expected_type, str) else expected_type
        if not any(_matches_type(instance, str(t)) for t in types):
            return False

    if "const" in schema and not _json_equal(instance, schema["const"]):
        return False
    if "enum" in schema and not any(_json_equal(instance, item) for item in schema["enum"]):
        return False

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            return False
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            return False
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            return False

    if isinstance(instance, int | float) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            return False
        if "maximum" in schema and instance > schema["maximum"]:
            return False
        if "multipleOf" in schema and instance % schema["multipleOf"] != 0:
            return False

    if isinstance(instance, list):
        if schema.get("uniqueItems") and len({repr(x) for x in instance}) != len(instance):
            return False
        if isinstance(schema.get("items"), dict):
            return all(_validate_instance(x, schema["items"]) for x in instance)

    if isinstance(instance, dict):
        props = schema.get("properties") or {}
        for req in schema.get("required") or []:
            if req not in instance:
                return False
        for trig, deps in (schema.get("dependentRequired") or {}).items():
            if trig in instance and any(d not in instance for d in deps):
                return False
        ap = schema.get("additionalProperties", True)
        for k, v in instance.items():
            if k in props:
                if not _validate_instance(v, props[k]):
                    return False
            elif ap is False or (isinstance(ap, dict) and not _validate_instance(v, ap)):
                return False
    return True


def _random_object_schema(rng: random.Random) -> tuple[dict[str, Any], dict[str, Any]]:
    """Generate a random (schema, witness_valid_instance) pair."""
    modes = rng.sample(["status", "limit", "flags", "extra_str"], k=rng.randint(2, 4))
    props: dict[str, Any] = {}
    required: list[str] = []
    witness: dict[str, Any] = {}

    if "status" in modes:
        choices = rng.sample(["open", "closed", "pending"], k=rng.randint(2, 3))
        props["status"] = {"type": "string", "enum": choices}
        if rng.choice([True, False]):
            required.append("status")
        witness["status"] = choices[0]
    if "limit" in modes:
        lo = rng.choice([1, 5, 10])
        hi = rng.choice([50, 100])
        mult = rng.choice([1, 5])
        props["limit"] = {"type": "integer", "minimum": lo, "maximum": hi, "multipleOf": mult}
        if rng.choice([True, False]):
            required.append("limit")
        witness["limit"] = 10
    if "flags" in modes:
        uniq = rng.choice([True, False])
        props["flags"] = {"type": "array", "items": {"type": "string"}, "uniqueItems": uniq}
        witness["flags"] = ["a", "b"]
    if "extra_str" in modes:
        min_l = rng.choice([1, 3])
        props["note"] = {"type": "string", "minLength": min_l}
        witness["note"] = "hello"

    ap = rng.choice([True, False])
    schema = {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": ap,
    }
    if not ap:
        witness = {k: v for k, v in witness.items() if k in props}
    return schema, witness


def _relax_schema(rng: random.Random, schema: dict[str, Any]) -> dict[str, Any]:
    """Generate a plausible candidate schema via random mutations (some relaxations)."""
    cand = copy.deepcopy(schema)
    if cand["required"] and rng.choice([True, False]):
        cand["required"] = cand["required"][:-1]
    if "limit" in cand["properties"] and rng.choice([True, False]):
        cand["properties"]["limit"]["minimum"] = 1
        cand["properties"]["limit"]["maximum"] = 100
        cand["properties"]["limit"]["multipleOf"] = 1
    if "status" in cand["properties"] and rng.choice([True, False]):
        cand["properties"]["status"]["enum"] = ["open", "closed", "pending", "archived"]
    if "flags" in cand["properties"] and rng.choice([True, False]):
        cand["properties"]["flags"]["uniqueItems"] = False
    if rng.choice([True, False]):
        cand["additionalProperties"] = True
    return cand


def test_property_reflexivity_and_permutation_invariance() -> None:
    rng = random.Random(42)
    for _ in range(50):
        schema, _ = _random_object_schema(rng)
        assert diff_schemas(schema, copy.deepcopy(schema), direction="input") == []
        assert diff_schemas(schema, copy.deepcopy(schema), direction="output") == []

        # Reordering properties & required list must stay non-breaking.
        reordered = copy.deepcopy(schema)
        reordered["properties"] = dict(reversed(list(schema["properties"].items())))
        reordered["required"] = list(reversed(schema["required"]))
        assert all(
            c.severity != "breaking"
            for c in diff_schemas(schema, reordered, direction="input")
        )


def test_differential_soundness_compatible_input_accepts_valid_old_witnesses() -> None:
    rng = random.Random(2026)
    checked_compatible = 0
    for idx in range(250):
        old_schema, witness = _random_object_schema(rng)
        if idx % 2 == 0:
            new_schema, _ = _random_object_schema(rng)
        else:
            new_schema = _relax_schema(rng, old_schema)
        assert _validate_instance(witness, old_schema)

        changes = diff_schemas(old_schema, new_schema, direction="input")
        if not any(c.severity == "breaking" or c.code == "TSD110" for c in changes):
            checked_compatible += 1
            assert _validate_instance(witness, new_schema), (
                f"Unsound compatible classification!\n"
                f"old={old_schema}\nnew={new_schema}\nwitness={witness}"
            )
    assert checked_compatible >= 50
