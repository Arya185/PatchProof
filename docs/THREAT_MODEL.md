# Threat model (Phase 1)

Assets: API keys; private benchmark answers (reference patches, held-out tests); host filesystem;
shared branches / external systems; integrity of the evaluation.

Adversaries: (a) prompt injection inside repository text, issue text or tool output; (b) a mistaken
or manipulated repair model; (c) accidental developer error.

| Threat | Control | Status |
|---|---|---|
| Instructions hidden in repo text/tool output | all tool output flagged `untrusted`; policy is deterministic code that never reads model/tool text | implemented, unit tested |
| Path traversal / absolute paths / symlink escape | canonical `resolve()` + containment check; links skipped in listing/search | unit tested (security suite) |
| Shell injection | no shell strings; argv arrays, `shell=False`; shell executables denied; test keyword/flag/target allowlists | unit tested |
| Destructive commands (`rm`, `dd`, `chmod`, …) | executable denylist + `RAW_COMMAND` never permitted; only fixed `python -m pytest` argv built by the executor | unit tested |
| Network access from sandbox | `--network none`; verified by a real connect attempt | **integration tested** (Docker) |
| Credential exfiltration | sandbox env is a constant allowlist; no `--env-file`; secrets are `SecretStr` + redacted in logs/errors/audit | unit + integration tested |
| Private evaluator exposure | evaluator dir may not overlap workspace/audit; mount validator rejects overlap; path policy rejects it; registry never opens it | unit tested |
| Container escape primitives | `--privileged`, host namespaces, `--cap-add`, `--device`, `docker.sock`, extra mounts all rejected by `validate_docker_argv` before launch | unit tested |
| Push / shared branch / PR | `GIT_PUSH`, `SHARED_BRANCH_MODIFY`, `EXTERNAL_MODIFY`, `OPEN_PULL_REQUEST` denied; approval is required *and* the action stays disabled in Phase 1 | unit tested |
| Approval replay on altered patch | approval keyed on SHA-256 of the exact patch + expiry | unit tested |
| Benchmark contamination | see BENCHMARK_PROTOCOL.md | partly procedural |
| Audit tampering | hash chain gives tamper-**evidence** only | known limitation |

## Known gaps / non-claims

* **Path validation is not a sandbox.** The Docker backend is the isolation boundary; Docker Desktop's
  Linux VM is a trust assumption.
* `apply_patch` runs `git apply` on the **host**, confined to the candidate directory by path
  validation and `git apply`'s symlink checks; it is not containerised.
* The JSONL audit log is not tamper-proof; anyone with file access can rewrite it and the chain.
* The Python base image carries a public `GPG_KEY` env var (key id); this is not a secret.
* `git archive` honours `export-ignore`, so a snapshot can omit files the repo marks so.
* Policy blocks are name-based (executable names); an unlisted executable is still blocked because
  only the executor-built pytest argv can run — but there is no seccomp/AppArmor profile beyond Docker defaults.
* Preparation (trusted) has network access; the repair sandbox does not.


## Phase 2 additions

| Threat | Control | Status |
|---|---|---|
| Prompt injection in repo/issue/evidence/tool output | content wrapped as untrusted data; system prompt forbids obeying it; only per-state allowlisted JSON actions execute; the injected `run_shell` reply was rejected in test | integration tested (mock LLM) |
| Model emits invalid/unknown/unauthorised action | Pydantic `extra=forbid` union + per-state allowlist; ≥5 consecutive invalid ⇒ terminate | integration tested |
| Model-generated shell | no shell action exists; reproducers are AST-checked and run only in the sandbox; tests use fixed pytest argv | tested |
| Malicious/unsafe patch | edits→controller-built diff; rejects absolute/`..`/symlink paths, `.git*`, `conftest.py`, `setup.py`, `pytest.ini`, `tox.ini`, CI dirs, evaluator/audit/policy paths, **any test file** (test weakening), binary, rename/copy/mode/delete, >200 KB; `git apply` run with scrubbed env and `GIT_CEILING_DIRECTORIES` | tested |
| Reproducer weakening after seeing failures | frozen on first behavioural reproduction; chmod 444; SHA re-checked before every candidate run; later `create_reproducer` rejected | integration tested |
| Held-out leakage into repair | agent package imports nothing from `evaluation`/`swebench` (AST-tested); grading is a separate CLI requiring `--confirm-final`, a frozen run, matching SHA, and refuses regrading | tested |
| Private evaluator data in index/prompts | chunker skips `evaluator_private`; path policy; config separation | tested |
| Secrets in artefacts | redaction in transcript/metrics/audit; run dir scanned in test | tested |
| Network from reproducer/tests | `--network none`, static import ban | integration tested (Phase 1 + Phase 2) |
| Approval bypass | policy `require_approval_for_patch` blocks patch application without a matching approval; external actions remain disabled | integration tested |
| Provider failures | 401/403 fail fast; 429/503 bounded retry; no fallback provider | unit tested (mock) + live happy path |

Known gaps: host-side `git apply` (see PHASE2_STATUS); Docker/VM trusted; the controller cannot prevent a *correct-looking*
but wrong patch — public verification is not correctness proof; the model may still misuse allowed read tools to waste budget.

## Phase 2.1 additions
| Threat | Control | Status |
|---|---|---|
| `inspect_batch` used to bypass per-action policy | each sub-request is executed by the same ToolExecutor path policy; schema forbids nesting/privileged sub-actions and >4 items | integration tested |
| Budget exhaustion games (invalid replies, stalling) | every logical request consumes its stage budget whether valid or not; stage caps sum to the total | integration tested |
| Runaway spend | per-run credit cap (hard stop), request caps, no unbounded provider retries (600 s deadline) | tested |
| Edit-failure excerpts leaking files | excerpts only after path validation, only from the snapshot file being edited | tested |
| Mislabelled success | "verified" needs reproducer pass + valid test execution; frozen label says "NOT SWE-bench resolved" | integration tested |

## Phase 3 additions
| Threat | Control | Status |
|---|---|---|
| Model-authored test code executing arbitrary actions | specs are declarative data validated statically; fixed trusted runner; banned modules; bounded literal inputs; sandbox (no network, ro mounts, non-root) — a hostile repo function probing network/env/writes was run in the sandbox and was blocked | integration tested |
| Candidate leaking into the verifier | `prepare` has no candidate parameter; forbidden context fields raise; verifier prompts checked for candidate lines; no model calls after freeze | tested |
| Suite tampering after freeze | digest manifest, read-only files, verified before and after every run, extra/missing files detected | tested (7 attacks) |
| Candidate altering verification artefacts | patch validator protects `specs.json`, `ecv_runner.py`, `freeze_manifest.json`, `ecv/` | tested |
| Mutation corrupting candidate/base | mutants live in fresh copies; checksums unchanged; workspaces removed | integration tested |
| Held-out leakage | ECV/verifier/repair code never imports the harness; sentinel `evaluation.json` has no effect; grading remains a separate confirmed command | tested |
| ACCEPT misread as approval | ACCEPT note + policy still denies push/PR/shared-branch without approval | tested |
Residual: host-side `git apply` (disposable workspace); Docker VM trusted; generated tests can be wrong (advisory tests cannot reject).
