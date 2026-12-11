# Phase 9.1 implementation summary (development-only verifier `ecv-next-expressibility-0.4`)

Provenance disclosure: this version was **not** used in the Phase 8 prospective campaign. Its design was informed by Phase 8 diagnostic failures (20 of 21 spec rejections at the rule stage `RULE_NOT_SUPPORTED_BY_EVIDENCE`, 1 at evidence identity; 17/17 corrections still rejected; zero unsupported-constraint reports). Any rerun on those already graded cases is exploratory, not prospective. The original release evidence (`evidence/MANIFEST.json`, tags `inferathon-submission-original`, `inferathon-qualifying-release`) is untouched.

Package `src/patchproof/ecv_next4/` (new; frozen `ecv_next`, `ecv_next2`, `ecv_next3` and every other package unchanged and reused by import/subclass):

| File | Role |
|---|---|
| `__init__.py` | `VERSION_3`, `VERSION_4`, `select_verifier(version)`: explicit selection, **no default**, unknown/missing raises |
| `registry4.py` | declarative rule registry (7 rules), consistency checks against the frozen matchers, registry digest |
| `prompt4.py` | prompt generated from the registry and the frozen typed-expression constants; generic examples only |
| `feedback4.py` | structured correction feedback (diagnostic only) for rule-stage and related codes; wraps the frozen feedback builder |
| `docexample.py` | strict static doctest parser (`ast` allowlists; never evaluates, imports or compiles documentation text) |
| `grounding4.py` | `validate_spec4`: new rule runs the staged validation; legacy rules delegate unchanged to frozen `validate_spec2` |
| `analyze4.py` | per-round analysis with `validate_spec4` (mirror of frozen `analyze_round2`) |
| `typed_runner4.py`, `execute4.py` | sandbox runner (Python 3.9 stdlib) with type-exact `strict_literal` comparison; payload compilation |
| `controller4.py` | `SuccessorController4(SuccessorController)`: prompt4/feedback4, validate_spec4, doc-example baseline classification, runner4, extra manifest fields |
| `census.py` + `scripts/census_oracle_expressibility.py` | offline static census |
| `protocol4.py`, `protocol_manifest_0_4.json/.sha256` | versioned manifest: parent version, frozen parent file hashes, source hashes, registry/prompt digests, parser limits, capabilities |

Tests: `tests/unit/test_ecv_next4.py`, `test_ecv_next4_doc.py`, `test_ecv_next4_census.py`.

Budget unchanged: 2 generation requests (initial + at most one correction), 4 mutation attempts, 60 s per execution; feedback makes no model calls; no generation after freeze.
