# Phase 9.3 analysis: SIE contribution to retrieval (small proxy evaluation)

**What was measured:** exact-target retrieval of a public SymPy function/method definition from one masked documentation sentence, on a scoped 1,269-chunk corpus (`sympy/ntheory`, `sympy/combinatorics`), using the production retrieval components. 24 main queries (15 category A, 9 B) after a separate 3-query pilot. **What was not measured:** retrieval of all evidence needed for a repair, repair success, other repositories. Labels are exact-target only, so precision@5 can never exceed 0.2 and recall@k equals target hit rate@k. No significance test; n=24.

## Main table (all-query denominators; no query failed, so completed-pair values are identical)
| Metric | B0 BM25 | B1 SIE embeddings | B2 SIE reranking (production pipeline) |
|---|---:|---:|---:|
| Eligible queries (attempted) | 24 | 24 | 24 |
| Completed under all conditions | 24 | 24 | 24 |
| Target in corpus | 24/24 | 24/24 | 24/24 |
| Target in initial candidate pool (shared) | 24/24 | 24/24 | 24/24 |
| Recall@5 (= target hit rate@5) | 0.875 | 1.000 | 0.917 |
| Recall@10 (= hit rate@10) | 1.000 | 1.000 | 0.958 |
| Precision@5 (exact-target labels only) | 0.175 | 0.200 | 0.183 |
| MRR | 0.823 | 0.882 | 0.803 |
| nDCG@10 | 0.865 | 0.912 | 0.841 |
| Target in final top-12 | 24/24 | 24/24 | 23/24 |
| Median retrieval latency, ms (cold cache; B1/B2 include provider calls) | 1.8 | 2749.0 | 3568.5 |
| Mean context tokens (12-item cap, 12k budget) | 3570 | 3337 | 3241 |
| Provider requests (embedding / rerank) pilot+main | 0 / 0 | 52 / 0 (shared) | 52 / 27 |

B1 and B2 come from one production semantic call per query, so the embedding requests are shared; B2 adds one rerank request per query. **B2 is the full production pipeline** (shortlist of 30 + reranker + production evidence selector), so its ordering mixes reranker and selector effects; they cannot be separated from these data.

## Paired changes (queries better / same / worse)
| Comparison | MRR better / same / worse | mean ΔMRR | R@5 better / same / worse | mean ΔR@5 | nDCG@10 better / same / worse | mean ΔnDCG |
|---|---|---:|---|---:|---|---:|
| B1-B0 | 5 / 14 / 5 | +0.059 | 3 / 21 / 0 | +0.125 | 5 / 14 / 5 | +0.047 |
| B2-B1 | 3 / 16 / 5 | -0.078 | 0 / 22 / 2 | -0.083 | 3 / 16 / 5 | -0.072 |
| B2-B0 | 3 / 19 / 2 | -0.019 | 2 / 21 / 1 | +0.042 | 3 / 19 / 2 | -0.024 |

## Candidate-pool ceiling
- Target in corpus: 24/24 (by construction). Target in the initial 200-candidate BM25 pool (with production symbol localisation): **24/24**: no first-stage failure, so no ranking loss can be attributed to the candidate pool.
- BM25 pool rank of the target: rank 1 in 18/24; ranks 2, 2, 4, 6, 6, 6 for the other six. The six non-rank-1 queries are the only ones where reordering could help; this is a strong ceiling effect (the query sentence is a verbatim sentence of the target's docstring).
- Dense (full-pool) rank of the target: rank 1 in 19/24, ranks 2-3 in 5. The target was in the reranked shortlist in 24/24. Conditional metrics equal the overall metrics (no pool misses).
- Only B2 lost a target from the final 12 (Q04: target dense rank 3, in the shortlist, but not in the final selection).

### Category A (masked summary sentence), n=15
| Metric | B0 | B1 | B2 |
|---|---:|---:|---:|
| recall@5 | 0.933 | 1.000 | 1.000 |
| mrr | 0.911 | 0.900 | 0.947 |
| ndcg@10 | 0.932 | 0.926 | 0.959 |

| Comparison | MRR better / same / worse | mean ΔMRR | R@5 better / same / worse | mean ΔR@5 | nDCG@10 better / same / worse | mean ΔnDCG |
|---|---|---:|---|---:|---|---:|
| B1-B0 | 2 / 10 / 3 | -0.011 | 1 / 14 / 0 | +0.067 | 2 / 10 / 3 | -0.006 |
| B2-B1 | 3 / 11 / 1 | +0.047 | 0 / 15 / 0 | +0.000 | 3 / 11 / 1 | +0.033 |
| B2-B0 | 2 / 13 / 0 | +0.036 | 1 / 14 / 0 | +0.067 | 2 / 13 / 0 | +0.027 |

### Category B (behaviour/contract sentence), n=9
| Metric | B0 | B1 | B2 |
|---|---:|---:|---:|
| recall@5 | 0.778 | 1.000 | 0.778 |
| mrr | 0.676 | 0.852 | 0.565 |
| ndcg@10 | 0.753 | 0.889 | 0.643 |

| Comparison | MRR better / same / worse | mean ΔMRR | R@5 better / same / worse | mean ΔR@5 | nDCG@10 better / same / worse | mean ΔnDCG |
|---|---|---:|---|---:|---|---:|
| B1-B0 | 3 / 4 / 2 | +0.176 | 2 / 7 / 0 | +0.222 | 3 / 4 / 2 | +0.136 |
| B2-B1 | 0 / 5 / 4 | -0.287 | 0 / 7 / 2 | -0.222 | 0 / 5 / 4 | -0.246 |
| B2-B0 | 1 / 6 / 2 | -0.111 | 1 / 7 / 1 | +0.000 | 1 / 6 / 2 | -0.110 |

## Examples that actually occurred
- Semantic ranking improved (B1 > B0): Q13 Prufer.size (rank B0/B1/B2 = 6/1/5, ΔMRR +0.83); Q14 PermutationGroup.is_normal (rank B0/B1/B2 = 6/1/3, ΔMRR +0.83); Q18 GroupHomomorphism.invert (rank B0/B1/B2 = 6/1/6, ΔMRR +0.83).
- Semantic ranking worsened (B1 < B0): Q04 is_extra_strong_lucas_prp (rank B0/B1/B2 = 1/3/None, ΔMRR -0.67); Q01 PermutationGroup.coset_table (rank B0/B1/B2 = 1/2/1, ΔMRR -0.50); Q19 Permutation.signature (rank B0/B1/B2 = 1/2/1, ΔMRR -0.50).
- Reranking improved (B2 > B1): Q01 PermutationGroup.coset_table (rank B0/B1/B2 = 1/2/1, ΔMRR +0.50); Q19 Permutation.signature (rank B0/B1/B2 = 1/2/1, ΔMRR +0.50); Q24 Partition.partition (rank B0/B1/B2 = 1/2/1, ΔMRR +0.50).
- Reranking worsened (B2 < B1): Q18 GroupHomomorphism.invert (rank B0/B1/B2 = 6/1/6, ΔMRR -0.83); Q13 Prufer.size (rank B0/B1/B2 = 6/1/5, ΔMRR -0.80); Q08 PermutationGroup.coset_unrank (rank B0/B1/B2 = 4/1/4, ΔMRR -0.75).
- Candidate-pool misses: none occurred.

## Reading
- **SIE embeddings (B1) did better than BM25 on this proxy, modestly:** recall@5 0.875 to 1.000 (3 queries better, 0 worse), MRR 0.823 to 0.882 (5 better, 5 worse). Gains come from queries where BM25 ranked the target 4th-6th (Q08, Q13, Q14, Q18 moved to rank 1; Q20 from 2 to 1); all five losses (Q01, Q04, Q06, Q19, Q24) were queries where BM25 already had the target at rank 1 or 2 and the dense ranking placed it at 2-3.
- **The full production SIE pipeline (B2) did not beat BM25 on MRR/nDCG** (0.803 vs 0.823) and was worse than B1, mainly in category B (ΔMRR B2-B1 = -0.287). It was better than B0 in category A on MRR (+0.036).
- All differences are small-sample point estimates; with 24 queries and 5-vs-5 win/loss counts they do not establish that SIE is better or worse than BM25.
- Latency: B0 1.8 ms vs B1 2749 ms and B2 3569 ms median, cold cache, includes provider round trips of 200+ items; this is not a production latency claim and cache-warm latency was not separately measured (main run: 3625 cache hits vs 822 misses, so most main-run embeddings were reused from earlier queries).

## Resource accounting (pilot + main; authorized in brackets)
Embedding requests 52 [60]; rerank requests 27 [60]; generation 0 [0]; HTTP attempts 81 incl. 2 metadata, 0 retries [200]; reported credits 1866 [5,000]; embedding chars 1,153,054 [6,000,000]; rerank chars 806,253 [3,000,000]; paid wall time 169.6 s [60 min]. Pilot: 495 credits (13 embedding + 3 rerank requests); main: 1371 credits (39 embedding + 24 rerank). Shared costs: corpus embeddings (reused through the production cache; 822+350 distinct texts embedded cold). Condition-specific: B1 = the embedding requests (shared with B2); B2 = + 27 rerank requests. Blocked requests 0; missing usage records: 2 metadata calls only.
