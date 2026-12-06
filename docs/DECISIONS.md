# Decisions

1. **Project root = `PatchProof/`.** That directory holds the venv, `cases/`, `scripts/` and its own
   `.git`. An older stray `../src/patchproof/registry.py` and empty `../tests/` in the parent
   directory were left untouched and are superseded by `PatchProof/src/patchproof/registry.py`.
2. **Index hygiene.** `.venv/`, `evaluator_private/`, `logs/` and `sie_models.json` had been staged in
   the inner repo. They were un-staged (`git rm --cached`; working files untouched) and a
   `.gitignore` was added. Nothing was committed.
3. **argparse CLI**, `requests`, `pydantic` — no Typer/httpx/LangChain/vector DB; fewer moving parts.
4. **SIE endpoints from official docs**: `GET /v1/models`, `POST /v1/encode/{model}`,
   `POST /v1/score/{model}`, Bearer auth, `Accept: application/json`. Default model IDs
   are `BAAI/bge-m3` (embedding) and `Qwen/Qwen3-Reranker-0.6B` (reranking). The docs' example
   reranker `BAAI/bge-reranker-v2-m3` was **not available** on the account's serverless catalogue and
   was replaced after live discovery (55 models listed). IDs are validated against live discovery
   capabilities before use, and remain configurable.
5. **Retries**: only 429 and 503 (plus timeouts/connection errors) are retried; max 3 retries;
   `Retry-After` honoured but capped at 60 s; 401/403 never retried.
6. **Sandbox image** `patchproof-sandbox:py39` (python:3.9-slim + mpmath + pytest) — SWE-bench uses
   Python 3.9 for SymPy. Built by a trusted command with network; run with none.
7. **Tests run on a read-only mount** of the candidate workspace; edits happen host-side through
   `apply_patch` only.
8. **Line count**: physical `.py` lines; total and non-test reported separately; the 50k claim is read
   from the measured number only.
9. **Held-out grading** is kept as a separate type that exposes no feedback channel.
10. `prepare_cases.py` now defaults private output to `../PatchProof-Evaluator/evaluator_private`
    (was `./evaluator_private`). Not re-run. Existing private files inside the repo tree are
    untouched; moving them is left to the user (see PHASE1_STATUS).
11. **SIE reranker default changed** to `Qwen/Qwen3-Reranker-0.6B` (config default, `.env.example`,
    docs) after live verification; no security control was altered.
12. **Gold validation vs repair.** Gold-patch runs are infrastructure validation only (they prove the
    environment can resolve an instance with the official reference patch). They say nothing about
    PatchProof's repair ability; no autonomous repair has been attempted.
13. **Generation model** `deepseek-ai/DeepSeek-V4.1-Flash-1017` via SIE `/v1/chat/completions`: chosen from live
    discovery (generation output, 1M context so a 12k-token evidence prompt fits; the 8k-context Qwen3.8-27B default
    would not). JSON action protocol instead of native tool calling (one uniform, validated path).
14. **`reasoning_effort="none"` default.** Observed live: `medium` returned empty content (runs sie-001/002). A short
    optional `thought` field replaces hidden reasoning.
15. **Model proposes edits, controller builds the diff.** Hand-written diffs fail on hunk arithmetic; exact-match edits
    (`old_text` must occur once) are deterministic and let the controller validate the real diff. The artefact is still a
    unified diff. Candidate is rebuilt from the snapshot every attempt, so a patch is always relative to the baseline.
16. **Own BM25** (~60 lines, deterministic) rather than adding `rank-bm25`; NumPy added for cosine.
17. **Test edits are always rejected** (not merely "unauthorised weakening"): bug-fix patches for this benchmark must
    not touch tests; this over-blocks legitimate test additions and is intentional for Phase 2.
18. **Docker validator** now allows one extra read-only `/repro` mount under the runs root; every other mount rule is
    unchanged. `PYTHONPATH=/workspace` was added to the sandbox env allowlist.
19. **Generic controller guards added after real runs** (dedupe with invalidation, inspection budget, closest-line hint);
    no case-specific hints. 15-generation default kept even though it bound the real runs.
20. **Not done:** held-out grading of any Phase 2 candidate; moving `git apply` into a container; native tool calling;
    exhaustive vector search; per-case retrieval-quality labels.
21. **Phase 2.1 stage budgets 12/6/14/8 (total 40), 5 attempts**, summing to the total so patching budget is always reserved; last stage turn limited to exit actions.
22. **Tool-call cap raised 30 → 60**, only because `inspect_batch` allows up to 4 lookups per model turn; every other execution/resource limit unchanged.
23. **Per-run credit cap 15,000** (hard stop). Credits are provider-reported; money conversion is documented-rate only (1 credit = $0.00001 per SIE FAQ), not verified billing.
24. **Generation retry policy follows SIE's own guidance** (retry only 429/503 with `Retry-After`, never after `X-SIE-Fallback-Error`, never timeouts); the embedding policy is unchanged.
25. **Class outlines instead of raw class header chunks** for symbol localisation (bases, class attributes, method names from `ast`), because headers split across chunks hid class attributes like `__slots__`.
26. **Pilot stop rule applied**: pilot 1 reached public verification, so no further paid pilots were run.
27. **ECV decisions are deterministic code**; no model is called after the suite is frozen (tested by call counters).
28. **Specs are data, not code**: a declarative schema + fixed reviewed runner; module/symbol resolved statically from the immutable snapshot (AST); banned modules; literal bounded JSON inputs; allowlisted relations.
29. **Strength**: only explicit-documented / public-test-supported, non-conflicting constraints produce *definitive* tests; inferred/hypothesised ones are advisory and can only cause ABSTAIN, never REJECT. A baseline failure alone never makes a test valid.
30. **Adequacy protocol** (heuristic, fixed before any historical result): ≥2 eligible mutants and score ≥ 0.67; unavailable adequacy ⇒ ABSTAIN. Mutation limited to functions the candidate touches.
31. **Spec prompt v2 + one correction round** added after live run `ecv-20590-002` showed schema errors in the model's own output (public diagnostics). Budget stays at 2 verifier requests.
32. **Advisory-failure policy left conservative (ABSTAIN)** even though it produced an ABSTAIN on B0's candidate through a flawed generated test; changing it after seeing that result would be post-hoc tuning.
33. **Not done**: containerised patch application (P1); official grading; ECV-guided revision.
34. **Phase 3.1 is versioned, not a rewrite**: policy `ecv-v1.1` is opt-in and recorded in each manifest; v1.0 code paths, manifests and digests are unchanged; a frozen suite is always judged under its own policy version.
35. **Adequacy ratio is exact (2/3)** in v1.1 (`killed*3 >= 2*eligible`); the v1.0 decimal 0.67 is kept for legacy reproducibility. Changed for representation consistency, not from any historical outcome.
36. **Materiality is frozen before candidate exposure** (rule: cites public issue evidence or >=2 provenance groups) and stored in the hashed manifest.
37. **Oracle validation is textual** (verbatim snippet in cited public evidence + literal in snippet); no semantic entailment is claimed and no additional LLM judge was added.
38. **Containerised patch application and operator F (changed-node reversal) were not implemented** within the Phase 3.1 timebox.
