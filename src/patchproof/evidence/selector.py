"""Provenance-aware greedy evidence selection under a token budget.

    S(e | E) = 0.4*R(e) + 0.3*T(e) + 0.3*C(e | E) - 0.3*D(e | E) + 0.3*P(e)     (Phase 2.1)

P  symbol prior from generic issue-symbol localisation (definition 1.0, base class 0.8, test 0.6,
   caller/doc 0.4; 0 when the item has no symbol link). Added in Phase 2.1.
Phase 2.1 gating: C is multiplied by min(1, max(R, P)/0.5), so diversity (new file/category) earns
nothing for low-relevance evidence; items with R < 0.1 and P = 0 are ineligible (the floor is lifted only
if no item in the pool clears it).

R  relevance: min-max normalisation over the candidate pool of the best available score
   (reranker score if present, else BM25). Pool-relative, NOT a probability.
T  heuristic source reliability by category (implementation 0.8, test 0.7, documentation 0.6).
   Hand-set prior; not learned and not calibrated.
C  marginal coverage vs the already selected set E: 0.4*new category + 0.2*new directory
   + 0.4*share of query terms newly covered (scaled x3, capped at 1).
D  redundancy vs E: 1.0 for same provenance group (duplicate/overlapping), otherwise the max Jaccard
   overlap of identifier-token sets with any selected item.
Weights are configurable. These are heuristic ranking scores, not calibrated probabilities.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath

from patchproof.evidence.models import EvidenceGroup, EvidenceItem, EvidenceSource, SourceType
from patchproof.evidence.provenance import build_groups
from patchproof.retrieval.lexical import tokenize
from patchproof.retrieval.semantic import RetrievedChunk

RELIABILITY = {"implementation": 0.8, "test": 0.7, "documentation": 0.6}


@dataclass(frozen=True)
class Weights:
    relevance: float = 0.4
    reliability: float = 0.3
    coverage: float = 0.3
    redundancy: float = 0.3
    symbol: float = 0.3  # Phase 2.1: bonus for exact symbol matches (definitions, bases, tests)
    min_relevance: float = 0.1  # items below this need a symbol prior to be eligible


@dataclass
class SelectedEvidence:
    item: EvidenceItem
    chunk_text: str
    chunk_id: str
    category: str
    est_tokens: int
    symbol_kind: str | None = None


@dataclass
class Selection:
    selected: list[SelectedEvidence]
    groups: list[EvidenceGroup]
    token_budget: int
    tokens_used: int
    pool_size: int
    mean_redundancy: float
    unique_files: int
    notes: list[str] = field(default_factory=list)


def category_of(r: RetrievedChunk) -> str:
    c = r.chunk
    if c.chunk_type == "doc":
        return "documentation"
    if (
        c.chunk_type == "test"
        or "tests" in PurePosixPath(c.path).parts
        or PurePosixPath(c.path).name.startswith("test_")
    ):
        return "test"
    return "implementation"


def source_type_for(category: str) -> SourceType:
    return {
        "implementation": SourceType.SOURCE_CODE,
        "test": SourceType.TEST,
        "documentation": SourceType.DOCUMENTATION,
    }[category]


def _relevance(pool: list[RetrievedChunk]) -> list[float]:
    raw = [r.rerank_score if r.rerank_score is not None else (r.bm25_score or 0.0) for r in pool]
    lo, hi = min(raw), max(raw)
    return [1.0 if hi == lo else (v - lo) / (hi - lo) for v in raw]


def select_evidence(
    pool: list[RetrievedChunk],
    *,
    query: str,
    max_items: int,
    token_budget: int,
    weights: Weights = Weights(),  # noqa: B008
) -> Selection:
    if not pool:
        return Selection([], [], token_budget, 0, 0, 0.0, 0)
    rel = _relevance(pool)
    q_terms = set(tokenize(query))
    toks = [set(tokenize(r.chunk.content)[:400]) for r in pool]
    cats = [category_of(r) for r in pool]
    items: list[EvidenceItem] = []
    for r, rv, cat in zip(pool, rel, cats, strict=True):
        c = r.chunk
        src = EvidenceSource.create(
            c.base_commit, c.path, c.start_line, c.end_line, source_type_for(cat)
        )
        src = src.model_copy(update={"symbol": c.symbol})
        items.append(
            EvidenceItem.from_text(src, c.content, retrieval_score=rv).model_copy(
                update={
                    "bm25_score": r.bm25_score,
                    "semantic_score": r.semantic_score,
                    "rerank_score": r.rerank_score,
                }
            )
        )
    _, gmap = build_groups(items)

    chosen: list[int] = []
    covered_terms: set[str] = set()
    covered_cats: set[str] = set()
    covered_dirs: set[str] = set()
    used = 0
    reasons: dict[int, str] = {}
    scores: dict[int, float] = {}
    reds: list[float] = []
    remaining = set(range(len(pool)))
    eligible_floor = lambda i: pool[i].symbol_prior > 0 or rel[i] >= weights.min_relevance  # noqa: E731
    any_eligible = any(eligible_floor(i) for i in range(len(pool)))
    while remaining and len(chosen) < max_items:
        best: tuple[float, int, str, float] | None = None
        relax = not any_eligible  # only when NOTHING in the pool clears the floor
        for i in sorted(remaining):
            tk = pool[i].chunk.est_tokens
            if used + tk > token_budget:
                continue
            if not relax and not eligible_floor(i):
                continue  # low-relevance evidence may not enter just because it is new
            cat = cats[i]
            d = "/".join(PurePosixPath(pool[i].chunk.path).parts[:2])
            new_terms = (toks[i] & q_terms) - covered_terms
            cov = 0.4 * (cat not in covered_cats) + 0.2 * (d not in covered_dirs)
            cov += 0.4 * min(1.0, 3 * len(new_terms) / max(1, len(q_terms)))
            gate = min(1.0, max(rel[i], pool[i].symbol_prior) / 0.5)
            cov *= gate  # diversity is only rewarded for evidence that is itself relevant
            red = 0.0
            for j in chosen:
                if gmap[items[i].evidence_id] == gmap[items[j].evidence_id]:
                    red = 1.0
                    break
                union = toks[i] | toks[j]
                red = max(red, len(toks[i] & toks[j]) / len(union) if union else 0.0)
            s = (
                weights.relevance * rel[i]
                + weights.reliability * RELIABILITY[cat]
                + weights.coverage * cov
                - weights.redundancy * red
                + weights.symbol * pool[i].symbol_prior
            )
            if (
                best is None
                or s > best[0] + 1e-12
                or (
                    abs(s - best[0]) <= 1e-12
                    and pool[i].chunk.chunk_id < pool[best[1]].chunk.chunk_id
                )
            ):
                best = (
                    s,
                    i,
                    f"R={rel[i]:.2f} T={RELIABILITY[cat]:.1f} C={cov:.2f} D={red:.2f} P={pool[i].symbol_prior:.1f}"
                    f"{'/' + str(pool[i].symbol_kind) if pool[i].symbol_kind else ''} ({cat})",
                    red,
                )
        if best is None:
            break
        s, i, why, red = best
        chosen.append(i)
        remaining.discard(i)
        used += pool[i].chunk.est_tokens
        covered_cats.add(cats[i])
        covered_dirs.add("/".join(PurePosixPath(pool[i].chunk.path).parts[:2]))
        covered_terms |= toks[i] & q_terms
        reasons[i], scores[i] = why, s
        reds.append(red)

    final_items = [
        items[i].model_copy(update={"selection_score": scores[i], "selection_reason": reasons[i]})
        for i in chosen
    ]
    groups, gm = build_groups(
        final_items,
        duplicate_locations={items[i].evidence_id: len(pool[i].chunk.also_at) for i in chosen},
    )
    final_items = [
        it.model_copy(update={"provenance_group": gm[it.evidence_id]}) for it in final_items
    ]
    selected = [
        SelectedEvidence(
            it,
            pool[i].chunk.content,
            pool[i].chunk.chunk_id,
            cats[i],
            pool[i].chunk.est_tokens,
            pool[i].symbol_kind,
        )
        for it, i in zip(final_items, chosen, strict=True)
    ]
    notes = [
        "Group membership records known shared origin only; it does not establish independence."
    ]
    return Selection(
        selected=selected,
        groups=groups,
        token_budget=token_budget,
        tokens_used=used,
        pool_size=len(pool),
        mean_redundancy=(sum(reds) / len(reds)) if reds else 0.0,
        unique_files=len({s.item.source.path for s in selected}),
        notes=notes,
    )


def passthrough_selection(
    pool: list[RetrievedChunk], *, max_items: int, token_budget: int
) -> Selection:
    """Baseline (B0): keep lexical order, only enforce the item and token budgets.

    No coverage/redundancy/reliability scoring is applied; groups are still computed so provenance
    is recorded identically in both configurations.
    """
    chosen: list[RetrievedChunk] = []
    used = 0
    for r in pool:
        if len(chosen) >= max_items:
            break
        if used + r.chunk.est_tokens > token_budget:
            continue
        chosen.append(r)
        used += r.chunk.est_tokens
    items = []
    for r in chosen:
        c, cat = r.chunk, category_of(r)
        src = EvidenceSource.create(
            c.base_commit, c.path, c.start_line, c.end_line, source_type_for(cat)
        )
        src = src.model_copy(update={"symbol": c.symbol})
        items.append(
            EvidenceItem.from_text(src, c.content, retrieval_score=r.bm25_score).model_copy(
                update={"bm25_score": r.bm25_score, "selection_reason": f"bm25 rank {r.bm25_rank}"}
            )
        )
    groups, gm = build_groups(
        items,
        duplicate_locations={
            it.evidence_id: len(r.chunk.also_at) for it, r in zip(items, chosen, strict=True)
        },
    )
    items = [it.model_copy(update={"provenance_group": gm[it.evidence_id]}) for it in items]
    selected = [
        SelectedEvidence(
            it, r.chunk.content, r.chunk.chunk_id, category_of(r), r.chunk.est_tokens, r.symbol_kind
        )
        for it, r in zip(items, chosen, strict=True)
    ]
    return Selection(
        selected=selected,
        groups=groups,
        token_budget=token_budget,
        tokens_used=used,
        pool_size=len(pool),
        mean_redundancy=0.0,
        unique_files=len({s.item.source.path for s in selected}),
        notes=["lexical passthrough: no coverage/redundancy scoring"],
    )
