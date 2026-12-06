# Retrieval and evidence design (Phase 2)

## Pipeline

```
issue / agent query
   │
   ├─ chunker (Python AST; line fallback; bounded text chunks)        immutable snapshot only
   ├─ BM25 index (own Okapi BM25, deterministic tie-break by chunk_id)
   │
   ├─ mode=lexical (B0):  top BM25 → budget filter → evidence
   └─ mode=sie     (B1):  BM25 top-200 → SIE embed (bge-m3, 1024-d, SQLite cache)
                          → NumPy cosine → top-30 → SIE rerank (Qwen3-Reranker-0.6B)
                          → provenance-aware greedy selector → ≤12 items / ≤12,000 tokens
```

**This is lexical-prefiltered semantic retrieval, not exhaustive vector search.** Only BM25's top
candidates are ever embedded (≈200 per query, ~1% of ~42.7k chunks), so a relevant chunk that BM25 misses
cannot be recovered by the semantic stage. This is a deliberate cost/latency trade-off, and a recall
ceiling.

## Chunking (`retrieval/chunker.py`)
* `ast.parse` only; source is never imported or executed. Historical syntax the host parser rejects
  becomes `line_fallback` windows (labelled `parser=line_fallback`, `chunk_type=line_window`).
* Functions, async functions, classes (header chunk + methods as children), methods, tests, module
  remainder windows. Chunks > 80 lines are split into 60-line windows with 10-line overlap and keep
  `parent_symbol`. `.rst/.md/.txt` become 40-line text chunks.
* Every chunk: deterministic `chunk_id` = sha256(case, commit, path, start, end, symbol, type)[:16], case id,
  base commit, path, line range, symbol, type, content, content SHA-256, parent, parser, estimated tokens
  (chars/4 — an estimate, not a tokenizer).
* Skipped: `.git`, caches, venvs, build dirs, symlinks, binaries (NUL), files > 1 MB, sensitive names,
  `evaluator_private`. Identical-content chunks are folded into the first occurrence with `also_at`
  keeping every location.
* The index is built **only from the immutable snapshot**; the candidate workspace is never indexed.
  Candidate-derived evidence would need `origin="candidate"` plus a `candidate_version` (enforced by the model).

## Lexical (`retrieval/lexical.py`)
Identifiers are emitted whole and split on snake_case/camelCase; dunder names are kept. Path and symbol are
weighted by repetition. BM25 k1=1.5, b=0.75.

## Embedding cache (`retrieval/cache.py`)
SQLite (WAL). Key = (provider, model, model version or `unknown`, SHA-256 of normalised input, config string).
Stores only vectors; no provenance, credentials or private data. Batches are single transactions; corrupt
rows are dropped and a corrupt database is quarantined (`*.corrupt-<ts>`) and recreated. Stats: hits, misses,
API calls, embedded items, latency.

## Evidence selection (`evidence/selector.py`)
`S(e|E) = 0.4·R + 0.3·T + 0.3·C(e|E) − 0.3·D(e|E)`, greedy under an item and token budget.

| Term | Definition | Assumption |
|---|---|---|
| R | min–max of the reranker score (BM25 score if absent) over the candidate pool | pool-relative; **not** a probability |
| T | 0.8 implementation / 0.7 test / 0.6 documentation | hand-set prior, not learned |
| C | 0.4·new category + 0.2·new directory + 0.4·min(1, 3·newly-covered query terms / query terms) | heuristic coverage proxy |
| D | 1.0 if same provenance group as a chosen item, else max Jaccard of identifier-token sets | similarity ≠ dependence |

Weights are configurable (`Weights`). None of these numbers is calibrated.

## Provenance (`evidence/provenance.py`)
Groups link items with identical content, overlapping line ranges in the same file/commit, or an explicitly
declared origin. A group records *known* shared origin; being in separate groups does **not** prove
independence. Nothing is removed for being conflicting; only exact duplicates are folded.

## Retrieval quality metrics
`retrieval_quality()` gives Recall@K, Precision@K and MRR against *independently labelled synthetic
fixtures*. No labels are derived from private data or reference patches.
