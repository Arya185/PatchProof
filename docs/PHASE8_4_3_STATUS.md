# Phase 8.4.3 — Global Inference Budget Enforcement (`patchproof-next-budget-0.7`, api-1.5)

DEVELOPMENT-ONLY. Scripted HTTP only; no paid inference, no live job. Evidence: `results/phase8_4_3/run_*/`. The Phase 8.4L NO-GO artifact is preserved unchanged.

## Provider request paths identified
All provider HTTP in the product runtime goes through `SIEClient._request -> session.request`: generation (`LLMClient._t`, `/v1/chat/completions`), embedding (`/v1/encode`), reranking (`/v1/score`) and metadata/capability discovery (`/v1/models`), each with its own retry loop. Roles using them: constraint extraction, verifier generation + correction, repair generation/revision (generation client); retrieval for the verifier pool and for the agent (SIE client). There is no other HTTP client in the runtime path.

## Architecture
`budget_next/controller.py` (one thread-safe `BudgetController` per job) and `budget_next/transport.py` (the gate). The gate replaces the bound `request` of each client's genuine `requests.Session` (so `is_real_transport` stays truthful) and: refuses unknown endpoints and unattributed requests; counts every attempt (including retries and metadata); never follows redirects; adapter-level retries are 0. `BudgetedSuccessorRuntime` (`budget_next/runtime.py`) builds the generation and SIE clients through the gate, so extraction, verifier, repair, embedding, reranking and capability lookups share one ledger. `GuardedLLM`/`RoleScopedSIE` refuse a client whose transport is not guarded by that controller. `worker_v15` runs successor jobs ONLY through a `BudgetedSuccessorRuntime` and only when `budget_binding.json` (written write-once by api-1.5 at job creation) matches the implementation digest; stable jobs delegate unchanged. Historical `LLMClient`/`SIEClient` defaults (e.g. max_retries=100) are untouched; clamping is per guarded instance.

## Enforced limits (hard, local; fixed constants, no user override)
candidates 3 (revisions 2) · verifier generation 2 (0 after freeze) · logical generation 20 · HTTP attempts 60 incl. retries and metadata · generation input tokens 100,000 · output reservations + consumed 12,000 · wall clock 600 s (one monotonic deadline, timeouts and retry sleeps clamped) · job retries 0 · retries per logical request 2 · tool-call and sandbox limits are the existing runtime values (settings `max_tool_calls`=60, public-test timeout 300 s; job concurrency 1).
Embedding: <=32 items, <=4,000 chars/item, <=140,000 chars/request, <=1,500,000 chars cumulative. Rerank: <=64 documents, <=1,600 chars/document, <=150,000 chars/request, <=600,000 chars cumulative.

## Token accounting (and its limit)
Input: conservative upper bound = UTF-8 bytes of the serialized request body + 512, per attempt (one token covers at least one byte; no local tokenizer for the target model exists). It is a bound, not a count; it is reconciled to provider-reported `prompt_tokens` when present (reservation retained when usage is missing or the request failed after dispatch; usage above the reservation halts the job). Consequence: the bound is several times larger than real usage, so the 100,000 allowance can be exhausted earlier than a real count would; this fails closed. Output: `max_tokens` is clamped to the remaining budget and reserved before dispatch.

## Credits
Soft target 15,000 on provider-reported `credits_charged` across all roles; checked before every dispatch. Missing usage is recorded as unknown (null in summaries), never zero. An already dispatched request may exceed the target; this is not a financial cap and provider-side billing is not verified.

## Deadline and cancellation
Checked before every attempt/retry; SIGTERM handler in `worker_v15` cancels the job's controller before the process exits; a cancelled or halted controller dispatches nothing. In-flight requests at termination are recorded as uncertain.

## Results
`tests/budget/` (22 tests): 17 transport-boundary tests (each blocked case asserts zero extra scripted-transport calls), integrated worker tests: full successor run on one shared ledger (roles extraction 1 / verifier 1 / repair 3, 10 authorised HTTP attempts = 10 seen by the transport, REJECT -> ACCEPT, counters never reset) and an exhausted-budget run (generation limit 4: no 5th generation dispatched, 9 attempts authorised = 9 seen, job FAILED/BUDGET_EXHAUSTED, lineage keeps the REJECT, no frozen candidate so export impossible). Mapping of the 28 requested tests: `transport_enforcement_tests.json`.

## Remaining gaps (honest)
Input tokens are an upper bound, not a provider count. Credits remain soft. The runtime's own meter (derived from the same limit) can stop a generation before the gate does (both fail closed). When budget is exhausted mid-revision the existing agent does not freeze the unfinished candidate, so the report shows BUDGET_EXHAUSTED/no candidate while the lineage artifact retains the REJECTed candidate. SIGTERM cancellation was tested at controller level, not by signalling a real worker subprocess. Real-network behavior (TLS, real 429/503 headers) is untested. Requests dispatched concurrently by an upstream provider are not observable.

## Commands
API: `python -m uvicorn patchproof.api.app_v15:default_app --factory --host 127.0.0.1 --port 8000` · worker (launched by the scheduler): `python -m patchproof.api.worker_v15 <job_id>` · website: `cd dashboard && npm run dev`.
