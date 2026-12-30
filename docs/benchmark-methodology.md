# Benchmark Methodology

All benchmarks live in `benchmarks/` and run completely offline without network calls or LLM APIs:

1. **Performance & Memory (`benchmarks/run_performance.py`):**
   - Environment: Python 3.12+ stdlib `time.perf_counter()` and `tracemalloc` peak memory tracking.
   - Protocol: `3` warmup iterations followed by `20` timed trials.
   - Percentile definition: nearest-rank percentile (`math.ceil(p / 100 * n) - 1`, so index `18` out of `20` for `p95`, avoiding off-by-one maximum bias).
   - Workloads: 100 synthetic schemas (`audit_tools`, `normalize_tool`, `diff_tools`) and all labeled pairs in `benchmarks/corpus/`.
2. **Contract Regression Corpus (`benchmarks/run_accuracy.py` & `benchmarks/corpus/`):**
   - Consists of **56 author-labeled schema pairs** (`40` multi-provider cases across OpenAI, Claude, Gemini, and MCP + `16` adversarial false-positive traps, false-negative traps, bool-vs-int distinction cases, recursive `$ref` constraint tightening, and depth-limit `>64` / `oneOf` / `allOf` / `not` / unresolved `$ref` cases).
   - Metrics reported via a full **3×3 confusion matrix** (`compatible` / `breaking` / `inconclusive`): `breaking_precision`, `breaking_recall`, `false_compatible_rate` (missed breaking regressions), `inconclusive_rate`, `analysis_coverage`, `conservative_inconclusive` (compatible cases flagged inconclusive rather than breaking), failure JSON-path location accuracy, and explicit `TSD110` detection rate.
   - Scope disclaimer: All 56 corpus pairs are author-curated regression/adversarial cases (`benchmarks/corpus/expected_results.json`); external production validation across third-party registries remains ongoing work.
3. **Property & External Reference Oracle (`benchmarks/run_differential.py`, `tests/test_differential_and_properties.py`, `tests/test_external_reference_oracle.py`):**
   - Verifies reflexivity (`diff(S, S) == []`), property/required permutation invariance, corpus schema validity, and bidirectional witness soundness across **500 randomized nested contract pairs per direction** (`1,000` directed checks in `benchmarks/results/differential_report.json`) plus `300` randomized unit-test pairs against `jsonschema.Draft202012Validator` (`4.26.0`) as an independent standards-based reference oracle.
