"""Ranking metrics with exact-target labels. With exactly one labelled relevant chunk per query, recall@k equals the target hit rate at k and precision@5 is hits/5 under the declared labels only."""

from __future__ import annotations

import math


def dedupe(ranked: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for r in ranked:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def query_metrics(ranked: list[str], relevant: set[str]) -> dict[str, float | int | None]:
    ranked = dedupe(ranked)
    pos = [i + 1 for i, c in enumerate(ranked) if c in relevant]
    first = pos[0] if pos else None

    def rec(k: int) -> float:
        return len({c for c in ranked[:k] if c in relevant}) / len(relevant) if relevant else 0.0

    dcg = sum(1.0 / math.log2(i + 1) for i in pos if i <= 10)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(relevant), 10) + 1))
    return {"first_relevant_rank": first, "relevant_ranks": pos, "recall@5": rec(5), "recall@10": rec(10), "precision@5": sum(1 for c in ranked[:5] if c in relevant) / 5,
            "mrr": 1.0 / first if first else 0.0, "ndcg@10": dcg / idcg if idcg else 0.0, "list_length": len(ranked)}


def mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def median(xs: list[float]) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def paired(a: list[float], b: list[float], eps: float = 1e-12) -> dict[str, float | int | None]:
    """b minus a over aligned queries: improved/unchanged/worsened counts and mean difference."""
    d = [y - x for x, y in zip(a, b, strict=True)]
    return {"n": len(d), "improved": sum(1 for x in d if x > eps), "unchanged": sum(1 for x in d if abs(x) <= eps), "worsened": sum(1 for x in d if x < -eps), "mean_difference": mean(d)}
