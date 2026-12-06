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


## Phase 2 additions

```
issue ──► Retriever ──► evidence (provenance groups, budgeted) ─┐
          ▲ BM25 / SIE embed+rerank (cache)                    ▼
          │                                         RepairAgent (state machine, controller-side limits)
          │                                          │ JSON action ▲ validated
          │                                          ▼             │
          └──────────── LLMClient (SIE chat/completions) ──── ActionPolicy ► ToolExecutor ► Docker sandbox
                                                       (read-only /workspace + read-only /repro; no network)
runs/<id>/{evidence,reproduction,attempt_N,candidate.patch,frozen,metrics}.json   ← outside every writable mount
```

States: INITIALIZE → RETRIEVE → INSPECT → REPRODUCE → PROPOSE_PATCH → POLICY_CHECK → APPLY_PATCH →
RUN_PUBLIC_TESTS → (REVISE → PROPOSE_PATCH)* → FREEZE → COMPLETE, with ABSTAIN / FAILED reachable; transitions are
table-checked (`agent/actions.py`). Limits (attempts, tool calls, generations, wall clock) are enforced by the
controller, independent of the prompt. The model proposes edits `(path, exact old_text, new_text)`; the controller
builds the unified diff from the immutable snapshot, validates it, rebuilds the candidate workspace from the snapshot,
applies it, and runs the frozen reproducer plus public tests on baseline and candidate. The agent package has no
import of the SWE-bench harness; held-out grading is the separate command `patchproof evaluate candidate`.

## Phase 2.1 additions
Symbol localisation (`retrieval/symbols.py`) feeds both modes; `agent/context.py` bounds and deduplicates model context; controller stages: inspect → reproduce → patch → verify, each with its own generation budget; actions added: `symbol_lookup`, `inspect_batch`. See PHASE21_STATUS.md.
