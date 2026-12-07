# Phase 8.3 — Proposed single live smoke run (PREPARED, NOT EXECUTED)

Requires separate explicit authorization. Not confirmatory evidence: adaptive to the frozen suite and tuned on synthetic fixtures. Do not reuse an already evaluated candidate. Do not tune after inspecting the outcome and relabel it confirmatory.

- Repository / commit: a FRESH small public Python fixture repository (to be created and pinned by exact 40-char commit before the run; candidate: a tiny `statslib` with an even-length `median` defect, public docs stating the even-length rule). Not medianlib-demo (already used in Phase 7.7).
- Public defect description: issue text states even-length median returns an element instead of the mean of the two middle elements.
- Supported capabilities: typed rule `median_even` / `median_odd` (ecv-next-grounding-0.2 registry).
- Models: repair = deepseek-ai/DeepSeek-V4.1-Flash-1017 (existing runtime config); verifier generation = same model; retrieval = BAAI/bge-m3 + Qwen/Qwen3-Reranker-0.6B (or lexical mode).
- Protocol digests: repair-next-0.4 (src/patchproof/repair_next/protocol_manifest_0_4.sha256) bound to ecv-next-controller-0.3.
- Budget: ECV generation <= 2 requests (before freezing only); repair <= 3 candidates, <= 40 agent generation requests, <= 15,000 provider credits hard stop (existing Limits), wall clock <= 20 min, mutation attempts <= 4.
- Independent correctness check: a separate script holding even/odd/two-element cases, written before the run, never given to the agent or verifier.
- Stop conditions: any integrity/safety failure, provider error, budget exhaustion, duplicate candidate (NO_PROGRESS), or ECV preparation without a frozen suite (then record NOT_RUN; do not fabricate coverage).
- Artifacts: results/phase8_3_live_smoke/<run_id>/ (fresh directory; no overwrite). No official grading, no auto apply/commit/push.
