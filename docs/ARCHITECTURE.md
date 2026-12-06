# Architecture (Phase 1)

```
            TRUSTED CONTROLLER (host process)                       UNTRUSTED SANDBOX
 ┌──────────────────────────────────────────────────┐        ┌────────────────────────────┐
 │ cli ─ config(SecretStr, redaction)               │        │ docker run --network none  │
 │   ├─ registry   (public cases only)              │        │  non-root, cap-drop ALL,   │
 │   ├─ prepare    (git object store → git archive) │ argv   │  no-new-privileges, ro root│
 │   ├─ tools: policy → executor ──────────────────────────► │  one bind mount of ONE case│
 │   │          (audit before/after every call)     │        │  workspace; tmpfs /tmp;    │
 │   ├─ approval (case,action,target,patch sha256)  │        │  minimal env; no secrets   │
 │   ├─ audit    (JSONL, hash-chained)              │        └────────────────────────────┘
 │   ├─ sie.client ───────────── HTTPS ──► Superlinked SIE (embed / rerank)
 │   ├─ evaluation.harness ─ SWE-bench 3.0.17 (trusted dir, logs never shown to agent)
 │   └─ evidence (typed scaffolding only)           │
 └──────────────────────────────────────────────────┘
```

The controller talks to SIE (and, later, the repair model) **outside** the sandbox; the sandbox has
no network and no credentials.

## Components

| Module | Role |
|---|---|
| `config.py` | pydantic-settings; `SecretStr`; secrets registered with `redact.py`; fails clearly when required values are missing; evaluator dir may not overlap workspace/audit dirs |
| `redact.py` | masks registered secrets and key-shaped tokens in logs, errors, reports |
| `sie/client.py` | SIE Serverless client: discovery, embed, rerank, retry (429/503, `Retry-After`, exponential backoff, bounded), schema validation, latency, request ID, capability checks. **No fallback provider.** |
| `registry.py` | public `cases/manifest.json` + `case.json` validation; rejects private fields |
| `prepare.py` | trusted fetch of one commit (depth 1) into a bare store; `git archive` export; tree id + deterministic snapshot SHA-256; line count with stated method |
| `tools/policy.py` | deterministic allow/deny; path canonicalisation; argv checks; test-command allowlist |
| `tools/executor.py` | `list_files`, `read_file`, `search`, `inspect_diff`, `run_tests`, `apply_patch` (isolated candidate workspace only) |
| `tools/docker_backend.py` | container hardening + static argv validator run before every `docker run` |
| `approval.py` | approvals bound to case/action/target/patch hash/expiry; external actions disabled in Phase 1 |
| `audit.py` | append-only JSONL; each line carries the hash of the previous line (tamper-*evident* only) |
| `evaluation/harness.py` | adapter over `swebench.harness.run_evaluation`; separates infra validation from held-out grading |
| `evidence/models.py` | typed `EvidenceItem/Source/Group`, `RetrievalResult`, `BehaviouralConstraint`, `VerificationResult`; deterministic IDs/hashes. No ECV logic. |

## Workspace layout

```
workspaces/<case>/snapshot   immutable (chmod a-w), exported source, no .git
workspaces/<case>/candidate  writable copy; only place patches are applied
trusted/objects/*.git        bare git object store (never mounted anywhere)
trusted/manifests/<case>.json commit, tree, snapshot checksum, line counts
trusted/evaluation/<run>/    SWE-bench logs/reports (may contain reference data; never shown to agent)
audit/*.jsonl                audit logs
```
