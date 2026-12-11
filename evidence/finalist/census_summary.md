# Phase 9.1 census: static grammar compatibility of documentation examples

**What this is:** an offline, deterministic, static count of how many documentation examples in one public snapshot are *syntactically compatible* with the new `doc_example` grammar. **What it is not:** a measure of verified oracle coverage, baseline agreement, defect relevance, or repair success. No example was executed; no model, SIE, or network call was made.

- Snapshot: SymPy 24562 public snapshot, sha256 `6d3b189ce1a746de019970eb4b854a0b14eb177b1a124af3041f8fccf04ff035` (1,944 files), digest verified against the digest recorded in the prospective index manifests before scanning.
- Parser `doc-example-parser-1`, census `ecv-next4-census-1`, verifier `ecv-next-expressibility-0.4`. Result digest `058e9835cdf5082dfd4e6ae64d74ee5b9cdc066e17924dd53cc708b359685ea2`. Runtime ≈ 6.9 s. Re-run twice: identical digests.
- Selection: all *.py under the snapshot except any path with a tests/test/testing directory component, a test_*.py / *_test.py name, or conftest.py (and .git/node_modules/__pycache__). Docstrings via `ast` (never imported). Examples split by `doctest.DocTestParser`.
- Python files: 1,505 total, 649 excluded as tests, 856 non-test modules scanned, 491 with ≥1 doctest example, 9,255 docstrings, 455,256 source lines, 121,824 non-blank docstring lines, 29,024 raw `>>>` lines in docstrings.

## Units (not interchangeable)
source line → non-blank docstring line → raw `>>>` prompt line → **complete documentation example** (prompt + continuation + expected output; the unit of the funnel) → eligible single-call example → grammar-compatible example → accepted-by-parser example → (requires execution at verification time, i.e. all accepted ones; not performed here).

### Python docstring examples (primary)

| Funnel stage (cumulative) | Count | % of complete examples |
|---|---:|---:|
| complete examples (doctest.DocTestParser) | 28,994 | 100.00% |
| with a non-empty expected-output block | 12,241 | 42.22% |
| one prompt line + exactly one output line (structure ok) | 10,719 | 36.97% |
| …and a single expression | 10,530 | 36.32% |
| …and a single call to a plain Name (eligible single-call) | 3,972 | 13.70% |
| …and grammar-compatible literal arguments | 621 | 2.14% |
| …and supported literal output = ACCEPTED by static parser | 390 | 1.35% |

Accepted whose callable is a top-level public def/class of the same file: **332**.

Rejections by code:

- `DOC_EXAMPLE_NO_EXPLICIT_OUTPUT`: 16,456
- `DOC_EXAMPLE_UNSUPPORTED_ARGUMENT`: 3,351
- `DOC_EXAMPLE_NOT_A_CALL`: 2,797
- `DOC_EXAMPLE_ATTRIBUTE_OR_DYNAMIC_CALLABLE`: 2,790
- `DOC_EXAMPLE_MULTILINE_OR_EXTRA_TEXT`: 1,476
- `DOC_EXAMPLE_KEYWORD_ARGUMENTS_UNSUPPORTED`: 489
- `DOC_EXAMPLE_UNSUPPORTED_CALLABLE`: 404
- `DOC_EXAMPLE_COMMENT_OR_DIRECTIVE`: 320
- `DOC_EXAMPLE_UNSUPPORTED_OUTPUT_TYPE`: 217
- `DOC_EXAMPLE_NOT_A_SINGLE_EXPRESSION`: 189
- `DOC_EXAMPLE_TOO_MANY_ARGUMENTS`: 64
- `DOC_EXAMPLE_OVERSIZED`: 23
- `DOC_EXAMPLE_STARRED_ARGUMENT_UNSUPPORTED`: 14
- `DOC_EXAMPLE_UNSUPPORTED_OUTPUT_REPRESENTATION`: 11
- `DOC_EXAMPLE_UNSTABLE_REPRESENTATION`: 3

### rst/md documentation-file examples (secondary; no same-module check)

| Funnel stage (cumulative) | Count | % of complete examples |
|---|---:|---:|
| complete examples (doctest.DocTestParser) | 4,764 | 100.00% |
| with a non-empty expected-output block | 2,203 | 46.24% |
| one prompt line + exactly one output line (structure ok) | 1,437 | 30.16% |
| …and a single expression | 1,371 | 28.78% |
| …and a single call to a plain Name (eligible single-call) | 434 | 9.11% |
| …and grammar-compatible literal arguments | 49 | 1.03% |
| …and supported literal output = ACCEPTED by static parser | 33 | 0.69% |

Accepted whose callable is a top-level public def/class of the same file: **0**.

Rejections by code:

- `DOC_EXAMPLE_NO_EXPLICIT_OUTPUT`: 2,463
- `DOC_EXAMPLE_MULTILINE_OR_EXTRA_TEXT`: 753
- `DOC_EXAMPLE_NOT_A_CALL`: 501
- `DOC_EXAMPLE_UNSUPPORTED_ARGUMENT`: 385
- `DOC_EXAMPLE_ATTRIBUTE_OR_DYNAMIC_CALLABLE`: 280
- `DOC_EXAMPLE_COMMENT_OR_DIRECTIVE`: 105
- `DOC_EXAMPLE_UNSUPPORTED_CALLABLE`: 103
- `DOC_EXAMPLE_NOT_A_SINGLE_EXPRESSION`: 66
- `DOC_EXAMPLE_KEYWORD_ARGUMENTS_UNSUPPORTED`: 50
- `DOC_EXAMPLE_UNSUPPORTED_OUTPUT_TYPE`: 13
- `DOC_EXAMPLE_OVERSIZED`: 6
- `DOC_EXAMPLE_TOO_MANY_ARGUMENTS`: 2
- `DOC_EXAMPLE_UNSUPPORTED_OUTPUT_REPRESENTATION`: 2
- `DOC_EXAMPLE_ELLIPSIS_OUTPUT`: 1
- `DOC_EXAMPLE_STARRED_ARGUMENT_UNSUPPORTED`: 1

## Legacy prose rules, same snapshot (authoritative frozen matchers, single spans)
- `line` unit: 75,336 spans; **0 supported**; 5 form-matched but rejected by the negation/alternative guard.
- `sentence` unit: 46,969 spans; **0 supported**; 6 guarded.

## Comparability and the earlier preliminary figures
The Phase 9.0 preliminary scan reported 801 modules, 29,133 prompt lines, 823 compilable, 43 prose matches. Those came from an ad-hoc scan with different unit definitions and file selection. This census supersedes them: counts differ (module selection, complete-example unit, additional output-representation checks), and the **43 prose matches were not reproduced**: the authoritative frozen matchers accept 0. The legacy rules (one-span prose forms) and the new rule (complete doctest examples) have different candidate units, so no ratio between them is claimed. Over one shared denominator (121,824 non-blank docstring lines) the counts are 0 legacy-matching lines vs 390 accepted examples, for scale only.

## Limitations
- Static grammar compatibility only: no example was executed, no baseline was run, no output was compared; nothing here shows a documented example is correct, current, applicable to a constraint, or relevant to any defect.
- Accepted does not mean usable: the approved symbol must still resolve in the evidence's module, the constraint must name the symbol, and the baseline must agree (disagreement is quarantined, never a defect oracle).
- `accepted_callable_defined_in_same_module` is a lexical check (top-level public def/class in the same file); it does not prove importability or that the name is the callable the example intends.
- Single snapshot (SymPy 24562) whose documentation is doctest-heavy and symbolic; do not extrapolate to other repositories.
- Whether the retrieval pipeline would select a given example as evidence for a constraint is not measured.
- Earlier preliminary figures (801 modules, 29,133 prompt lines, 823 compilable, 43 prose matches) came from an ad-hoc scan with different unit definitions and file selection; this census supersedes them. Its counts differ (see `counts`), and the 43 prose matches were NOT reproduced: the authoritative frozen matchers accept 0 single lines and 0 sentences here.
