# Contributing to `toolschema-doctor`

Thank you for helping improve `toolschema-doctor`! First-time open-source contributors, Python developers, QA/SDET engineers, JSON Schema enthusiasts, and AI/MCP builders are all welcome.

## 5-Minute Local Development Setup

`toolschema-doctor` uses **zero external runtime dependencies** (Python 3.10+ stdlib only) and installs development tools (`pytest`, `ruff`, `jsonschema`) via `[project.optional-dependencies] dev`.

### Linux & macOS

```bash
git clone https://github.com/anjalisrgi/toolschema-doctor.git
cd toolschema-doctor
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

### Windows (PowerShell)

```powershell
git clone https://github.com/anjalisrgi/toolschema-doctor.git
cd toolschema-doctor
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

## Exact Verification Commands

Run these before pushing or opening a pull request:

```bash
# Lint source, tests, and benchmark scripts
ruff check src tests benchmarks

# Run full unit, property, differential, and Draft 2020-12 oracle tests
pytest -q

# Evaluate the 56-pair multi-provider & adversarial regression corpus
python benchmarks/run_accuracy.py

# Run randomized Draft 2020-12 differential witness benchmark (500 pairs/direction)
python benchmarks/run_differential.py --pairs 500 --seed 20261230

# Run latency/memory and compatibility benchmark suites
python benchmarks/run_performance.py
```

On Windows PowerShell without activating `.venv`, prefix binaries with `.\.venv\Scripts\`.

## Architecture Overview

Every module under `src/toolschema_doctor/` has a single clear responsibility:

| File | Responsibility |
|---|---|
| `src/toolschema_doctor/models.py` | Core data models (`ToolSpec`, `Diagnostic`, `ToolBudget`, `AuditReport`, targets) |
| `src/toolschema_doctor/loader.py` | Loads JSON tool definitions and statically parses Python `@tool` functions via `ast` (zero code execution) |
| `src/toolschema_doctor/checker.py` | Provider rules (`openai-strict`, `gemini`, `claude`, `mcp`) and diagnostic generation (`TSD001`–`TSD012`) |
| `src/toolschema_doctor/normalizer.py` | Dereferences local `#/$defs` / `#/definitions` and transforms schemas into provider-compatible envelopes |
| `src/toolschema_doctor/_diff_models.py` | `SchemaChange`, `SchemaDiffReport`, compatibility direction, and inconclusive CI exit policies |
| `src/toolschema_doctor/_diff_rules.py` | Modular compatibility rules (types, enums, numeric bounds, scalar/collection/object constraints, `anyOf`) |
| `src/toolschema_doctor/diff.py` | Cycle-safe recursive schema/tool comparison engine (`diff_schemas`, `diff_tools`, `TSD101`–`TSD110`, configurable `max_depth`) |
| `src/toolschema_doctor/witness.py` | Zero-dependency Draft 2020-12 subset validator, deterministic counterexample synthesizer, and conflicting-constraint diagnostics |
| `src/toolschema_doctor/budget.py` | Prompt token footprint estimator across descriptions and parameter trees |
| `src/toolschema_doctor/migrate.py` | Cross-provider migration readiness analyzer, trace replay, and HTML report generator |
| `src/toolschema_doctor/cli.py` | CLI entry point (`check`, `normalize`, `budget`, `diff`, `migrate`) |

Additional design context lives in [docs/architecture.md](docs/architecture.md), [docs/design-decisions.md](docs/design-decisions.md), and [docs/benchmark-methodology.md](docs/benchmark-methodology.md).

## First Contribution Walkthrough

1. Browse open issues tagged [`good first issue`](https://github.com/anjalisrgi/toolschema-doctor/labels/good%20first%20issue) or [`help wanted`](https://github.com/anjalisrgi/toolschema-doctor/labels/help%20wanted).
2. Comment on the issue before starting so maintainers can answer setup questions and avoid overlapping work.
3. Fork the repository, create a focused branch (e.g. `git checkout -b test/unicode-property-names`), and keep each PR scoped to one concern.
4. Add tests under `tests/` covering **both** the failing/positive case and an explicit negative control (and both `--direction input` and `--direction output` when touching `diff` rules).
5. Run `ruff check src tests benchmarks` and `pytest -q`, then open a PR referencing the issue (`Closes #<number>`).

### Reference Examples

- Clean contract diff & oracle test examples: [tests/test_diff.py](tests/test_diff.py) and [tests/test_external_reference_oracle.py](tests/test_external_reference_oracle.py)
- Modular PR/commit pattern: see commit [`a7af55b`](https://github.com/anjalisrgi/toolschema-doctor/commit/a7af55b) (diff engine modularization + `Draft202012Validator` oracle + 3-class confusion matrix) and [benchmarks/corpus/expected_results.json](benchmarks/corpus/expected_results.json).

## PR Acceptance Criteria & Review Standards

- **Zero runtime dependencies:** `dependencies = []` in `pyproject.toml` must remain empty; any external validation/test tooling goes in `[project.optional-dependencies] dev`.
- **Green CI across platforms:** Changes must pass `ruff check src tests benchmarks` and `pytest -q` across Ubuntu and Windows (Python 3.10–3.13).
- **Focused scope:** Keep bug fixes, tests, and documentation well-scoped with a clear explanation of *why* the change works.
- **No unverified claims:** Only report test results or benchmark numbers you observed locally after your final edit.

## Review & Contributor Recognition

- Maintainer goal is to respond to issue questions and review open pull requests promptly with actionable feedback.
- Every contributor with a merged PR is acknowledged in [CHANGELOG.md](CHANGELOG.md) and the corresponding GitHub Release notes.
