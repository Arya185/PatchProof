"""Provenance grouping for evidence items.

Groups record *known* shared origin: identical content, overlapping line ranges in one file, or an
explicitly declared origin. Semantic similarity may hint at redundancy but never proves source
dependence, and absence of a shared group does NOT prove independence.
"""

from __future__ import annotations

import hashlib

from patchproof.evidence.models import EvidenceGroup, EvidenceItem


class _UF:
    def __init__(self, n: int) -> None:
        self.p = list(range(n))

    def find(self, x: int) -> int:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def build_groups(
    items: list[EvidenceItem],
    *,
    duplicate_locations: dict[str, int] | None = None,
    known_origins: dict[str, str] | None = None,
) -> tuple[list[EvidenceGroup], dict[str, str]]:
    """Return (groups, evidence_id -> group_id). Deterministic for a given input order.

    duplicate_locations: evidence_id -> number of additional identical locations folded in.
    known_origins: evidence_id -> explicit origin label (items sharing a label are grouped).
    """
    n = len(items)
    uf = _UF(n)
    reasons: dict[int, set[str]] = {i: set() for i in range(n)}
    for i in range(n):
        for j in range(i + 1, n):
            a, b = items[i], items[j]
            if a.content_hash == b.content_hash:
                uf.union(i, j)
                reasons[i].add("duplicate")
                reasons[j].add("duplicate")
            elif (
                a.source.path == b.source.path
                and a.source.repo_commit == b.source.repo_commit
                and a.source.origin == b.source.origin
                and a.source.start_line <= b.source.end_line
                and b.source.start_line <= a.source.end_line
            ):
                uf.union(i, j)
                reasons[i].add("overlap")
                reasons[j].add("overlap")
    if known_origins:
        by_label: dict[str, int] = {}
        for i, it in enumerate(items):
            lab = known_origins.get(it.evidence_id)
            if lab is not None:
                if lab in by_label:
                    uf.union(by_label[lab], i)
                else:
                    by_label[lab] = i
    members: dict[int, list[int]] = {}
    for i in range(n):
        members.setdefault(uf.find(i), []).append(i)
    groups: list[EvidenceGroup] = []
    mapping: dict[str, str] = {}
    for root in sorted(members):
        idx = members[root]
        ids = tuple(sorted(items[i].evidence_id for i in idx))
        gid = "grp_" + hashlib.sha256("|".join(ids).encode()).hexdigest()[:12]
        rel = "singleton"
        if len(idx) > 1:
            rs = set().union(*(reasons[i] for i in idx))
            rel = (
                "duplicate"
                if "duplicate" in rs
                else "overlap"
                if "overlap" in rs
                else "declared_origin"
            )
        folded = sum((duplicate_locations or {}).get(items[i].evidence_id, 0) for i in idx)
        labels = {
            known_origins[items[i].evidence_id]
            for i in idx
            if known_origins and items[i].evidence_id in known_origins
        }
        desc = f"{rel}: {len(idx)} item(s)" + (
            f", +{folded} identical location(s) folded" if folded else ""
        )
        groups.append(
            EvidenceGroup(
                group_id=gid,
                description=desc,
                evidence_ids=ids,
                relation=rel,
                shared_origin=sorted(labels)[0] if labels else None,
            )
        )
        for e in ids:
            mapping[e] = gid
    return groups, mapping
