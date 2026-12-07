# Phase 7.3.1B status: product reliability corrections

No live inference was performed. All results below that involve a model are SCRIPTED (mock) and show plumbing only, not model performance.

## Confirmed root causes (from 7.3.1A) and what changed
1. **Repair agent:** the model nested `list_files` in `inspect_batch` five times; the frozen prompt shows the batch as read/search/symbol only without saying other actions are forbidden, and the feedback was raw schema text. Fix: schema-derived capability text, explicit nested/standalone rules, actionable feedback, optional single-action mode (`ProductRepairAgent`).
2. **ECV:** prompt called `precondition_checks` optional while the validator effectively requires it when a constraint lists preconditions; the correction round only covered parse-stage rejections. Fix: product guidance, coverage assessment, one bounded semantic correction round before suite freezing (`ProductECVController`).
3. **New finding while building the mocked run:** `DOCUMENTED_LITERAL` needs the expected literal inside the verbatim quotation and the cited evidence must have documentation trust. A docstring inside an implementation chunk is not documentation, and the median fixture's contract had no documented example literal. This probably explains the three `DERIVATION_NOT_IN_EVIDENCE` results (still unconfirmed because the old specs were not stored). Guidance now states both rules; the fixture contract now documents `median([1, 2, 3, 4])` is `2.5` in its README and docstring (README is the documentation-trust evidence). The failed job used the old fixture and is unchanged.

## Extension points used
`RepairAgent._prompt`, `RepairAgent._generate`, `ECVController._classify_v11`, and wrappers around the model clients. No frozen file was edited (tests assert the agent, retrieval, mutation, policy, executor, docker backend, registry and prepare sources are unchanged in git). A first draft accidentally shadowed a parent method name (`_public`); it was caught by the mocked end-to-end test and renamed.

## Coverage limits
Keyword rules only; unmapped preconditions are quarantined; "numbers" is checked on literals; no new predicate kinds were added.

## Product protocol
`product-protocol-1.0`, manifest `src/patchproof/product/product_protocol_manifest.json`, digest recorded in the neighbouring `.sha256` file and verified by `verify_manifest()`. Historical protocol 1.2.1 untouched. Regenerate the manifest after any product source change (`write_manifest()`).

## Mocked integration (scripted inference)
Scripted extraction, verifier and agent: first spec lacks checks (quarantined, `PRODUCT_COVERAGE:UNCOVERED`), exactly one correction request (total verifier requests 2), corrected spec passes, suite frozen, nested `list_files` rejected with actionable feedback and not executed, valid standalone `list_files` then a reproducer and patch run through real sandboxed tools, public tests pass, candidate frozen after the suite, ECV verification returned ACCEPT with mutation 3/3 eligible killed. This is a scripted flow and says nothing about real-model reliability.

## Tests
Product tests: 121 passed. Full-suite, security, Ruff, protocol and integrity results are in the completion report.

## Remaining blockers
No live validation of the corrections; model behavior with the new prompts is unknown; keyword coverage is crude; the 3 derivation failures remain unconfirmed; no approval/export; no API; no dependency provisioning.
