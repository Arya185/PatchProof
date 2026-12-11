# Mentor Q&A preparation (23 questions)

Rules for every answer: separate **Measured** (recorded results, with denominators), **Capability** (what the architecture does, not a performance claim) and **Future** (proposal, not done). No claim of superiority over other research systems. Numbers: Finalist Evidence tab / `dashboard/public/data/finalist.json`. If you do not know, say "that is not measured".

**1. Why are passing tests insufficient?**
*Measured:* Historical SymPy case 20590: a candidate passed 227 of 227 public tests and was independently UNRESOLVED; our verifier rejected it (BUG_NOT_FIXED). One case, one run per arm; the other arm's candidate was resolved, so this illustrates the gap, not a rate. *Capability:* public tests only encode what the project already checks; a patch can satisfy them and still miss the reported behavior.

**2. How is PatchProof different from SWE-agent?**
*Capability:* SWE-agent-style systems are autonomous repair agents (they explore, edit and test). PatchProof's emphasis is what happens after a candidate exists: evidence-grounded constraints, independent verification, abstention and human approval, plus an evidence retrieval layer built on Superlinked SIE. They are complementary; we make no claim of being better at repair. *Measured:* prospective campaign, 3 cases, 2 candidates graded independently, 1 resolved; no comparison against another system was run.

**3. How is ECV different from ordinary test generation?**
*Capability:* ECV (evidence-guided counterexample verification) does not let a model invent the expected answer. A typed specification must cite evidence; a trusted rule derives the expected value from the evidence span; the test is frozen before the candidate is seen; a failing baseline alone is never treated as a defect. Ordinary generated tests often assert what the (possibly buggy) code already does. *Measured:* 23 of 23 invalid specifications failed closed in the scripted validation.

**4. Why does the verifier abstain?**
*Capability:* when required constraints are not covered by a valid, baseline-consistent oracle, the policy returns ABSTAIN rather than guessing; missing mutation evidence also prevents ACCEPT. *Measured:* in the recorded product job it abstained (REQUIRED_CONSTRAINT_UNVERIFIED) while public tests passed and an independent fixture check passed; the system did not claim certification. In the scripted check, an uncovered defect constraint gave ABSTAIN.

**5. Why did the historical verifier fail on SymPy?**
*Measured:* in the prospective diagnostics, 21 specifications were generated; 20 were rejected at the rule stage (RULE_NOT_SUPPORTED_BY_EVIDENCE) and 1 for implementation-only evidence; none became usable, so no frozen suite existed and ECV evaluated 0 of 4 attempts. *Interpretation (hypothesis):* the six legacy rule forms were too narrow for real SymPy documentation; the diagnostics identify the bottleneck but do not prove its cause.

**6. What changed in version 0.4?**
*Capability:* a seventh rule for strict documentation examples (static AST parsing, one literal call and answer, type-exact comparison), a grammar-aware prompt generated from a rule registry, structured correction feedback, and baseline classification that never turns a failing documentation example into a defect oracle. Frozen protections (no generation after freezing, hash checks, abstention rules) are unchanged. *Disclosure:* the design was informed by the Phase 8 failures, so reruns on those cases are exploratory.

**7. Does 0.4 improve live-model generation?**
*Measured:* corrected controlled experiment (6 constructed fixtures, 18 requests): documentation positives 2/2 under 0.4 vs 0/2 under 0.3; shared-grammar positives 2/2 under both with identical specifications; 0 incorrect acceptances in 12 fixture-conditions. *Not shown:* any improvement in shared-grammar generation; the documentation difference reflects the expanded grammar and the guidance together; module identity and evidence offsets were supplied, so span computation was not tested. *Earlier experiments:* original E2 failed 12/12 at the module stage; E2-R (post-hoc) produced 0 usable oracles.

**8. Why is the documentation census only 1.35%?**
*Measured (static):* 390 of 28,994 complete documentation examples in one SymPy snapshot are parser-compatible (856 non-test modules; 3,972 single-call; 621 with compatible arguments). *Why:* SymPy doctests are mostly symbolic setup, multi-statement, or use non-literal arguments. This counts grammar compatibility only; nothing was executed and it is not verified coverage. *Future:* other repositories may be more favorable; not measured.

**9. Why do documentation examples provide regression coverage only?**
*Capability:* a documented example describes intended current behavior; if the baseline already satisfies it, the test preserves that behavior. If the baseline contradicts it, documentation may simply be stale, so the example is quarantined as "potential defect, unconfirmed" and never used to certify a repair. *Measured:* in the scripted validation a stale example was quarantined in both variants and never became a defect oracle.

**10. How did the mutation experiment work?**
*Measured:* 8 hand-constructed mutants of a benign list module; 2 predeclared exclusions (one equivalent, one invalid); 6 eligible. Public tests killed 2; public plus documentation-example regression tests killed 5 (3 additional); 1 survived both. The public tests were deliberately minimal and the mutants predeclared, so this is a constructed demonstration of the mechanism, not a real-world improvement.

**11. What did Superlinked contribute?**
*Capability:* SIE embeddings and a reranker over a BM25 candidate pool in PatchProof's retrieval path (also used in the recorded product job). *Measured (proxy, 24 queries, scoped SymPy corpus):* SIE embeddings improved Recall@5 from 0.875 to 1.000 and MRR from 0.823 to 0.882 (5 queries better, 14 same, 5 worse); the full pipeline with reranking did not beat BM25 on MRR (0.803). BM25 already ranked the target first in 18 of 24 queries. *Not claimed:* repair improvement, significance.

**12. Why did the full reranking pipeline perform worse?**
*Measured:* B2 MRR 0.803 vs B1 0.882, mainly in the 9 behaviour-sentence queries (B2 minus B1: 0 better, 4 worse in that category). *What we do not know:* B2 is the production pipeline (reranker plus the evidence selector), so we cannot separate the two. *Hypotheses (untested):* the selector's diversity step reorders items; the reranker has a small context window for these chunks. *Future:* ablate the selector and reranker separately.

**13. Why not use BM25 alone?**
*Measured:* BM25 is extremely fast (median 1.8 ms) and strong on queries that share words with the target; embeddings recovered the target at rank 1 in cases where BM25 had it at rank 4-6 (4 queries) and raised Recall@5 from 21 to 24 of 24. *Honest view:* on this proxy BM25 is hard to beat on MRR for most queries; a hybrid is the reasonable design, and the real-repair value of the semantic stage is not established.

**14. How expensive is retrieval?**
*Measured (provider-reported, cold cache, not billing):* pilot plus main used 52 embedding requests, 27 rerank requests and 1,866 credits for 27 queries, including the shared cost of embedding a ~1.3k-chunk corpus; the main 24 queries used 1,371 credits. Embeddings are cached, so repeat queries are cheaper; latency was ~2.7 s (embeddings) and ~3.6 s (full pipeline) vs 1.8 ms for BM25 on a cold cache. *Not claimed:* production latency or cost.

**15. Does PatchProof improve repair success?**
*Measured:* no such claim. Prospective: 3 cases, 2 unique candidates independently graded, 1 resolved, 1 not, 1 case without a candidate; ECV evaluated 0 of 4 attempts, so its effect is not estimable. Controlled experiments measure verifier and retrieval behavior on constructed fixtures or proxies.

**16. How do you prevent held-out test leakage?**
*Capability:* held-out test names, official patches and detailed harness output stay in a separate evaluator directory outside the agent's reach; the agent and verifier only see public material; each unique candidate gets one independent evaluation, no retries. *Measured:* the Phase 9 experiments used only newly constructed fixtures, no held-out material.

**17. How do you handle destructive actions and untrusted code?**
*Capability:* agent actions go through a policy dispatcher; code runs in a restricted Docker sandbox (no network, read-only root, no Docker socket, limited mounts); exports need explicit human approval with risk acknowledgement; audit logs are hash-chained (tamper-evident only). *Measured:* recorded security validation 37 of 37 expected outcomes, 29 of 29 prohibited operations blocked, 0 executed. *Not claimed:* multi-tenant security; resource limits were checked by configuration, not by exhaustion.

**18. Is the public deployment a live repair service?**
No. It is a static recorded demonstration with curated public evidence and no backend; repairs, approvals and exports require the local application. The public site does not yet contain the Phase 9 evidence (not redeployed).

**19. Why did the unauthorized inference incident happen?**
*Measured:* a test run in a process that held provider credentials reached a paid experiment entry point (two experiment folders each defined a module named `protocol`, and a frozen script imports it at call time). It made 16 requests, about 1,263 reported credits, and overwrote one historical ledger file. It was an experiment and test isolation failure across separately authorized paths, not a failure of the product runtime budget controller.

**20. How did you contain it?**
*Measured:* the overwritten ledger was restored byte-for-byte (hash equals its manifest digest) and the accidental ledger preserved; accidental outputs were excluded from every metric; the two test files were fixed. Then we built an OS-enforced validation sandbox (no credentials, network denied except loopback, repository write-protected, paid entry points unreadable) and verified it with a harmless simulated request; the first draft let a connect through and the self-test caught it before use. Details: `docs/PHASE9_INCIDENT_REPORT.md`.

**21. What is the biggest remaining technical limitation?**
Oracle expressibility and evidence: the verifier could not evaluate any prospective candidate, only about 1.35% of SymPy documentation examples fit the new grammar (static), and live-model oracle generation was demonstrated only on constructed fixtures with module identity and offsets supplied. *Future:* test model-found spans and modules; broaden oracle types.

**22. What would you improve before the final round?**
*Future (proposals; no further experiments are authorized now):* demo reliability and presentation; a retrieval proxy with weaker lexical overlap; ablating the reranker and selector; prospective verification with frozen suites; letting the model locate evidence spans and modules itself.

**23. How could PatchProof become a commercial product?**
*Future (proposal):* a local-first or self-hosted repair-review assistant for teams that want evidence-backed, auditable AI patches: PR-time verification and abstention reports, retrieval over private repositories with Superlinked, approval workflows and audit trails. Not yet validated with users, and no business claim is made on current evidence.

---
**Likely follow-ups and one-liners.** "Is 5 of 6 impressive?" No: constructed fixtures, minimal public tests, shows the mechanism. "Is 1.000 recall good?" It is a proxy with a ceiling effect. "Are credits dollars?" No: provider-reported usage, not verified charges. "Why only SymPy?" Cost and time; generalization is not claimed.
