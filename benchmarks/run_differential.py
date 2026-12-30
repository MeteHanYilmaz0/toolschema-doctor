"""Run randomized nested-contract differential evaluation against jsonschema Draft 2020-12."""

from __future__ import annotations

import argparse
import copy
import json
import platform
import random
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from toolschema_doctor import diff_schemas  # noqa: E402

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _pkg_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "not-installed"


def _random_leaf(rng: random.Random) -> tuple[dict[str, Any], list[Any]]:
    kind = rng.choice(["int", "number", "string", "enum", "bool_or_int", "array"])
    if kind == "int":
        lo = rng.choice([0, 5, 10])
        hi = lo + rng.choice([10, 30])
        return (
            {"type": "integer", "minimum": lo, "maximum": hi},
            [lo - 1, lo, lo + 5, hi, hi + 1, 1.5, "s"],
        )
    if kind == "number":
        lo = rng.choice([0.0, 2.5])
        hi = lo + rng.choice([10.0, 50.0])
        return (
            {"type": "number", "minimum": lo, "maximum": hi},
            [lo - 1, lo, lo + 1.5, hi, hi + 1, True],
        )
    if kind == "string":
        min_l = rng.choice([1, 3])
        max_l = min_l + rng.choice([4, 8])
        return (
            {"type": "string", "minLength": min_l, "maxLength": max_l},
            ["", "a" * min_l, "b" * (min_l + 2), "z" * (max_l + 1), 1],
        )
    if kind == "enum":
        opts = rng.sample(["open", "closed", "pending", "archived"], k=rng.randint(1, 3))
        return (
            {"type": "string", "enum": opts},
            ["open", "closed", "pending", "archived", "other", 1],
        )
    if kind == "bool_or_int":
        vals = rng.choice([[True], [False], [True, False], [1], [0], [1, 0]])
        return {"enum": vals}, [True, False, 1, 0, "true"]
    lo = rng.choice([0, 1])
    hi = lo + rng.choice([1, 3])
    uniq = rng.choice([False, True])
    s: dict[str, Any] = {
        "type": "array",
        "items": {"type": "string"},
        "minItems": lo,
        "maxItems": hi,
    }
    if uniq:
        s["uniqueItems"] = True
    return s, [[], ["a"], ["a", "a"], ["a", "b"], ["a", "b", "c", "d", "e"]]


def _build_nested_contract(
    rng: random.Random, depth: int = 0
) -> tuple[dict[str, Any], dict[str, list[Any]]]:
    keys = ["alpha", "beta", "gamma"]
    props: dict[str, Any] = {}
    pool: dict[str, list[Any]] = {}
    for k in keys[: rng.randint(1, 3)]:
        if depth < 1 and rng.random() < 0.35:
            sub_schema, sub_pool = _build_nested_contract(rng, depth + 1)
            props[k] = sub_schema
            sub_samples = []
            for _ in range(4):
                obj = {sk: rng.choice(sv) for sk, sv in sub_pool.items() if rng.random() < 0.8}
                sub_samples.append(obj)
            pool[k] = sub_samples
        else:
            leaf_s, leaf_vals = _random_leaf(rng)
            props[k] = leaf_s
            pool[k] = leaf_vals
    req = [k for k in props if rng.random() < 0.5]
    schema = {
        "type": "object",
        "properties": props,
        "required": req,
        "additionalProperties": rng.choice([True, False]),
    }
    return schema, pool


def _mutate_contract(
    rng: random.Random, base: dict[str, Any], pool: dict[str, list[Any]]
) -> dict[str, Any]:
    """Produce a plausible candidate evolution (widened, narrowed, or reordered)."""
    cand = copy.deepcopy(base)
    mode = rng.choice(["widen", "narrow", "reorder"])
    if mode == "reorder":
        cand["properties"] = dict(reversed(list(cand["properties"].items())))
        cand["required"] = list(reversed(cand.get("required", [])))
        return cand

    for _prop_name, prop_schema in cand["properties"].items():
        if prop_schema.get("type") == "integer":
            if mode == "widen":
                prop_schema["type"] = rng.choice(["integer", "number"])
                prop_schema["minimum"] = prop_schema["minimum"] - 2
                prop_schema["maximum"] = prop_schema["maximum"] + 5
            else:
                prop_schema["minimum"] = prop_schema["minimum"] + 2
        elif prop_schema.get("type") == "string" and "enum" in prop_schema:
            if mode == "widen" and "archived" not in prop_schema["enum"]:
                prop_schema["enum"] = [*prop_schema["enum"], "archived"]
            elif mode == "narrow" and len(prop_schema["enum"]) > 1:
                prop_schema["enum"] = prop_schema["enum"][:-1]
        elif prop_schema.get("type") == "string" and "minLength" in prop_schema:
            if mode == "widen":
                prop_schema["minLength"] = max(0, prop_schema["minLength"] - 1)
                prop_schema["maxLength"] = prop_schema["maxLength"] + 2
            else:
                prop_schema["minLength"] = prop_schema["minLength"] + 2
        elif "enum" in prop_schema and prop_schema["enum"] in ([True], [False]):
            if mode == "narrow":
                prop_schema["enum"] = [1] if prop_schema["enum"] == [True] else [0]
        elif (
            prop_schema.get("type") == "object"
            and isinstance(prop_schema.get("properties"), dict)
            and mode == "widen"
        ):
            prop_schema["additionalProperties"] = True
            prop_schema["required"] = []

    if mode == "widen":
        cand["required"] = cand["required"][:-1] if cand["required"] else []
        cand["additionalProperties"] = True
        if (
            base.get("additionalProperties", True) is False
            and rng.random() < 0.4
            and "extra_opt" not in cand["properties"]
        ):
            cand["properties"]["extra_opt"] = {"type": "string"}
            pool["extra_opt"] = ["opt", 1]
    else:
        if rng.random() < 0.4:
            cand["additionalProperties"] = False
    return cand


def _sample_objects(
    rng: random.Random, pool: dict[str, list[Any]], n: int = 16
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    ordered_keys = sorted(pool)
    for _ in range(n):
        obj: dict[str, Any] = {}
        for k in ordered_keys:
            if rng.random() < 0.75:
                obj[k] = rng.choice(pool[k])
        if rng.random() < 0.2:
            obj["extra"] = "unexpected"
        out.append(obj)
    return out


def run_differential_benchmark(pairs: int = 500, seed: int = 20261230) -> dict[str, Any]:
    """Compare diff_schemas against Draft202012Validator across random nested contracts."""
    from jsonschema import Draft202012Validator

    rng = random.Random(seed)
    stats: dict[str, dict[str, int]] = {
        "input": {
            "total_pairs": pairs,
            "compatible_classified": 0,
            "breaking_classified": 0,
            "inconclusive_classified": 0,
            "false_compatible_witnessed": 0,
            "compatible_witness_verified": 0,
            "breaking_witnessed": 0,
        },
        "output": {
            "total_pairs": pairs,
            "compatible_classified": 0,
            "breaking_classified": 0,
            "inconclusive_classified": 0,
            "false_compatible_witnessed": 0,
            "compatible_witness_verified": 0,
            "breaking_witnessed": 0,
        },
    }
    counterexamples: list[dict[str, Any]] = []

    for idx in range(pairs):
        old_s, old_pool = _build_nested_contract(rng)
        if idx < pairs // 2:
            new_s, new_pool = _build_nested_contract(rng)
            combined_pool = {
                k: old_pool.get(k, []) + new_pool.get(k, [])
                for k in sorted(set(old_pool) | set(new_pool))
            }
        else:
            combined_pool = copy.deepcopy(old_pool)
            new_s = _mutate_contract(rng, old_s, combined_pool)

        samples = _sample_objects(rng, combined_pool, n=16)
        old_val = Draft202012Validator(old_s)
        new_val = Draft202012Validator(new_s)

        for direction in ("input", "output"):
            changes = diff_schemas(old_s, new_s, tool_name="fuzz", direction=direction)
            has_breaking = any(c.severity == "breaking" for c in changes)
            has_inconclusive = any(c.code == "TSD110" for c in changes)
            bucket = stats[direction]

            if has_breaking:
                bucket["breaking_classified"] += 1
                for s in samples:
                    if direction == "input":
                        if old_val.is_valid(s) and not new_val.is_valid(s):
                            bucket["breaking_witnessed"] += 1
                            break
                    elif new_val.is_valid(s) and not old_val.is_valid(s):
                        bucket["breaking_witnessed"] += 1
                        break
            elif has_inconclusive:
                bucket["inconclusive_classified"] += 1
            else:
                bucket["compatible_classified"] += 1
                counterexample = None
                for s in samples:
                    if direction == "input":
                        if old_val.is_valid(s) and not new_val.is_valid(s):
                            counterexample = s
                            break
                    elif new_val.is_valid(s) and not old_val.is_valid(s):
                        counterexample = s
                        break
                if counterexample is not None:
                    bucket["false_compatible_witnessed"] += 1
                    if len(counterexamples) < 5:
                        counterexamples.append(
                            {
                                "pair_index": idx,
                                "direction": direction,
                                "witness": counterexample,
                                "old_schema": old_s,
                                "new_schema": new_s,
                            }
                        )
                else:
                    bucket["compatible_witness_verified"] += 1

    return {
        "environment": {
            "python": platform.python_version(),
            "system": f"{platform.system()} {platform.release()} ({platform.machine()})",
            "jsonschema": _pkg_version("jsonschema"),
            "seed": seed,
            "pairs_per_direction": pairs,
        },
        "directions": stats,
        "counterexamples": counterexamples,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run randomized Draft 2020-12 differential witness benchmark."
    )
    parser.add_argument("--pairs", type=int, default=500, help="Number of random pairs")
    parser.add_argument("--write", action="store_true", help="Write differential_report.json")
    args = parser.parse_args(argv)

    report = run_differential_benchmark(pairs=args.pairs)
    if args.write:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        out = RESULTS_DIR / "differential_report.json"
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(
        f"Differential benchmark ({args.pairs} pairs/direction, "
        f"jsonschema {report['environment']['jsonschema']}):"
    )
    for d, s in report["directions"].items():
        print(
            f"  {d:<6}: compatible={s['compatible_classified']} "
            f"(false_compatible={s['false_compatible_witnessed']}), "
            f"breaking={s['breaking_classified']} (witnessed={s['breaking_witnessed']}), "
            f"inconclusive={s['inconclusive_classified']}"
        )
    if report["counterexamples"]:
        print("Counterexamples:")
        print(json.dumps(report["counterexamples"], indent=2))

    total_fc = sum(s["false_compatible_witnessed"] for s in report["directions"].values())
    return 0 if total_fc == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
