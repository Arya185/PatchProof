# Product architecture (Phase 7.2: ingestion and isolation milestone)

Local-first repair workspace for user repositories, built beside the frozen research code. Phase 7.2 delivers only safe acquisition and job isolation. No model call, repair, ECV run or API server exists yet.

## Modules (`src/patchproof/product/`)
| Module | Role |
|---|---|
| `config.py` | `ProductConfig`: finite limits, storage root, overlap check against historical directories |
| `jobs.py` | `JobPaths`: per-job directories (mode 0700), canonical-path checks, job-ID syntax |
| `ingest.py` | URL/ref validation, hardened git acquisition, tree inspection, snapshot export, cleanup on failure |
| `case_factory.py` | `ProductCase` (validated job metadata) and `ProductCaseRecord` (runtime-compatible adapter) |
| `environment.py` | Static dependency policy; reports SUPPORTED, UNSUPPORTED or UNVERIFIED environment |

## Flow
1. Parse and validate the GitHub URL; rebuild the canonical remote internally (`https://github.com/<owner>/<repo>.git`).
2. Check that github.com resolves only to public addresses.
3. Create `product_data/jobs/<job_id>/{trusted,workspaces,meta,home}`.
4. Resolve the ref to a full commit SHA (`git ls-remote` with explicit `refs/heads/`, `refs/tags/` patterns).
5. Fetch that one commit (`--depth 1`, no tags, no submodules) into a job-private bare object store under a live size cap and wall-clock timeout.
6. Inspect the tree from the object database before extracting: reject symlinks, gitlinks, special entries, unsafe paths, oversize files, too many files.
7. Export through `HardenedPreparer` (a thin subclass of the existing `Preparer`): `git archive` plus the tar `data` filter, read-only snapshot, SHA-256 manifest, separate disposable candidate workspace.
8. Re-validate the extracted tree, verify the digest, enforce the job disk limit, write `meta/case.json`.

Any failure removes the job directory and leaves no partial job.

## Generic case adapter
`CaseRecord.datasets` must be a non-empty subset of `{verified, lite}`, so a user repository cannot be a plain `CaseRecord` without a false benchmark label. `ProductCaseRecord` subclasses `CaseRecord` and overrides only that validator (it requires `datasets == []`). Every other `CaseRecord` rule still runs (instance-ID syntax, 40-hex commit, non-empty statement, owner match), `model_construct` is not used, and `registry.py` is unchanged. Instance IDs are `<owner>__<name>-<number>` derived from the job ID. The benchmark registry still rejects an empty dataset list (tested).

Compatibility with downstream components (`RepairAgent`, `ECVController`, `Retriever`) is by type and attribute use only. They were not run in this phase, so full compatibility is **not yet verified**.

## Limits (defaults, all finite)
Acquisition timeout 120 s (5 to 600), fetched object store 50 MiB, 5,000 files, 1,000,000 bytes per file, path depth 12, path length 240, job disk 250 MiB, one concurrent job, Python 3.9 runtime, test profile `pytest-py39-no-network`.

## Not implemented
ZIP upload; the FastAPI layer; retrieval, repair and ECV on product jobs; job queue and cancellation; approval-bound download; dependency provisioning; per-job sandbox images.

## Phase 7.3: generic repair runtime (`runtime.py`, `result.py`, `safety.py`)
`ProductRuntime` assembles the existing, unmodified engines around a job: `HardenedPreparer` (snapshot), `Retriever` (job-scoped index and cache, `evaluator_dir=None`), `ECVController` (policy `ecv-v1.1`, suites under `job/runs/ecv/`), `RepairAgent` with `ToolExecutor`, `ActionPolicy` and `DockerBackend` (mount root = the job's workspaces, forbidden = historical directories and credential directories in HOME), and a job-scoped `AuditLog`. All artifacts live under `product_data/jobs/<job_id>/{index,cache,runs,audit,results,report}`.

Pipeline: validate snapshot, environment check (static), sandbox mount/env preflight, build index, ECV prepare (suite frozen before any candidate exists), repair agent, candidate freeze, public tests, ECV verify against the frozen suite when one exists, structured report. If preparation abstains, the repair attempt proceeds, no suite is invented, verification is NOT RUN and an uncertified candidate is reported as `NOT_RUN`, never `ACCEPT`.

`ProductReport` states: NO_CANDIDATE, PUBLIC_TESTS_FAILED, ACCEPT, REJECT, ABSTAIN, NOT_RUN, UNSUPPORTED_ENVIRONMENT, PROVIDER_FAILURE, BUDGET_EXHAUSTED, INFRASTRUCTURE_FAILURE. Unmeasured fields are `None`. A shared `Meter` caps output tokens, requests and wall time across all model clients; reports carry `mocked_inference` so mocked runs can never be mistaken for live results. `independent_check` runs trusted correctness checks in the sandbox on a copy of the candidate workspace, outside the agent loop.

Compatibility finding: `ProductCaseRecord` works with `Preparer`, `Retriever`, `ECVController`, `RepairAgent`, `ToolExecutor` and `DockerBackend` (exercised in tests and one live run). Benchmark assumptions found: `CaseRecord.datasets` (solved by the subclass), the hard-coded Python 3.9 / mpmath / pytest sandbox image, and `ActionPolicy`'s `evaluator_dir` argument (given a nonexistent product path; it has no meaning for product jobs).

## Phase 7.3.1B: product reliability corrections (`agent_adapter.py`, `ecv_adapter.py`, `diagnostics.py`, `protocol.py`)
- **`ProductRepairAgent`** subclasses the unmodified `RepairAgent` and overrides only `_prompt(allowed)` and `_generate(allowed)` (verified extension points). It appends schema-derived action capabilities (nested batch operations come from `InspectBatch`'s own union: read_file, search, symbol_lookup; `list_files` must be standalone), edits the batch line of the system prompt, and turns parser errors into actionable feedback built from the schema and the current allowed set. Parsing, state restrictions and the invalid-action limit stay in the parent. `action_mode="single"` removes `inspect_batch` from both the advertised and the enforced allowed set. Invalid actions are never rewritten or executed.
- **`ProductECVController`** subclasses `ECVController` and overrides only `_classify_v11` (inside `prepare`, before `freeze_suite`). It adds verifier guidance (via `GuidedVerifierLLM`), a deterministic precondition-coverage assessment, and at most one semantic correction round that reuses the existing total verifier-request cap. Specs that fail coverage are dropped before the parent runs its unchanged semantic/oracle/baseline gates.
- **Precondition coverage policy `product-precondition-coverage-1`:** free-text preconditions are mapped by fixed keyword rules to the existing predicate kinds (non-empty -> `arg_nonempty`, list -> `arg_type list`, sorted -> `arg_sorted`, integer -> `arg_type int`/`arg_int_range`, string -> `arg_type str`). "Numbers" is verified directly on the literal inputs (no frozen predicate exists). "Imported/available/module" is treated as covered by the existing approved-symbol validation. Any unmapped precondition is UNSUPPORTED and the spec is quarantined. Outcomes: NOT_REQUIRED, COVERED, UNCOVERED, UNSUPPORTED, VIOLATED. This is keyword matching, not natural-language entailment.
- **Diagnostics** (`report/diagnostics/agent_requests.jsonl`, `ecv_prepare.json`): per request state, allowed set, proposed and nested action types, validation outcome, feedback category, executed tool count, hashes and lengths of replies; for ECV the evidence IDs and provenance groups, constraint IDs and required preconditions, per-spec semantic and coverage outcomes, correction outcome, response hashes, funnel. No raw provider text; strings are clipped and secret-looking values redacted; files are bounded (400 records or 256 KiB).
- **Protocol `product-protocol-1.0`** (`product_protocol_manifest.json` plus `.sha256`, `verify_manifest()`): product source digests, prompt versions and hashes, action-capability configuration, coverage policy, correction budgets, engine versions and a reference digest of the active historical protocol file. It never modifies protocol 1.2.1.

## Phase 7.4: API layer (`src/patchproof/api/`)
FastAPI app (`app.py`) over a file-backed `Store` (atomic JSON, `flock`ed read-modify-write, sequence-numbered `api_events.jsonl`), a single-active-job `Scheduler` with a process-safe lock and bounded queue, and a subprocess `worker` that runs the unmodified `ProductRuntime`. Execution state, repair outcome and ECV decision are separate fields. Recorded jobs are read from their existing reports and never modified. See `docs/API.md`.

## Phase 7.5: website (`dashboard/src/`)
`App.tsx` is the application shell (hash routing, no router dependency): Repair Workspace (default), Job History, job detail (`#/jobs/<id>`), Safety Center (product controls), and Research Lab, which embeds the six historical research pages (`research/ResearchLab.tsx`) unchanged in data and caveats. Product code is in `src/product/`: `api.ts` (typed client; the session token is kept in memory only, sent as `X-PatchProof-Token`, never stored or placed in a URL), `logic.ts` (pure, unit-tested helpers), `ui.tsx`, and the pages. Same-origin `/api` is proxied by the Vite dev/preview server to the local API. Job progress uses `EventSource` with sequence tracking, de-duplication, `?after=` resume, bounded reconnect and cleanup on unmount.

## Phase 7.6: approval and export (`api/approval.py`, `api/app_v12.py`)
`assess()` computes a deterministic, fail-closed export eligibility from server-side artifacts; `ApprovalService` grants (reusing `ApprovalStore`), revokes and exports under the job's process-safe lock. Frontend: the candidate review panel calls `/approval`, requires explicit acknowledgements, and downloads through `GET /patch` with the token header, verifying the SHA-256 in the browser before saving.
