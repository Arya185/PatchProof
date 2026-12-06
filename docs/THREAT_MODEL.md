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
