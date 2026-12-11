# Oracle grammar and capability summary (`ecv-next-expressibility-0.4`)

Registered rules (rule ids): `median_even`, `median_odd`, `mean_all`, `explicit_example`, `member_value`, `length_equals` (legacy, validated by the frozen `validate_spec2`, unchanged) and **`doc_example`** (new).

## `doc_example`: accepted shape (everything else is rejected with a typed `DOC_EXAMPLE_*` code)
- Evidence trust must be `documentation`. Issue/test evidence → `DOC_EXAMPLE_REQUIRES_DOCUMENTATION_EVIDENCE`; implementation evidence → `IMPLEMENTATION_ONLY_EVIDENCE`.
- Evidence identity (case, commit, cited by constraint, digest) and the span (≤512 code points) are validated first; the validator slices the span itself.
- Span = one `>>> name(args)` prompt line + exactly one output line. No continuation, comment/directive, ellipsis, traceback, multiple prompts or extra text.
- Parsing is `ast.parse(mode="eval")` then an **allowlist walk**; never `eval/exec/compile/import`, no attribute traversal, comprehensions, lambdas, starred, keywords or dynamic callables.
- Callable: a plain public `Name` (no leading `_`, not on a deny-list of nondeterministic/dangerous names). ≤4 positional arguments.
- Arguments: int (|n|≤10^12), finite float, str (≤128), bool, None, list (≤8 items, depth ≤2). No tuples, dicts, sets, bytes, complex, expressions.
- Output: exactly one literal int/float/str/bool/list. `None` is rejected (ambiguous); object reprs with addresses, exceptions, ellipsis, tuples, dicts, fractions and non-finite floats are rejected. Comparison is **value-based, strictly type-exact and recursive** (no `repr` comparison; `1 != 1.0`, `True != 1`).
- Applicability: the constraint must list the approved symbol in `applicable_symbols`; the specified call and arguments must equal the documented call exactly; any model-supplied expected value must equal the value parsed from the evidence span.
- Expected value comes from the evidence span only: never from the baseline, never from the model.

## Baseline classification (controller)
`regression_preservation` (baseline satisfies the documented example; usable, regression coverage only) · `potential_defect_unconfirmed` (baseline contradicts it; **quarantined, not usable, never a defect oracle**, recorded with `DOC_EXAMPLE_BASELINE_DIVERGENCE` and a defect-relevance note) · `uncertain` (unstable or exception-in-repository) · `invalid_generated_test` (setup error) · `infrastructure_failure` (timeout/no result). A doc-example test never counts as bug-reproduction coverage, so a defect constraint it cites stays uncovered and `ACCEPT` stays blocked.

## Unchanged protections
No generation after freeze; candidate never shown to the generator; frozen-suite, snapshot and runner hash checks before candidate evaluation (extended to runner4); patch-hash check; mutation-adequacy requirement; `NOT_RUN` separate from `ABSTAIN`; fail closed on any unsupported or ambiguous input.

## Not supported (reported as unsupported constraints; the prompt instructs the model to abstain)
Symbolic objects/assumptions, multi-statement or setup-dependent examples, keyword arguments, attribute/method calls, exceptions (`raises`), tuples/dicts/sets, `repr`-only outputs, float tolerance in doc examples, nondeterministic output, examples in issue text or tests.
