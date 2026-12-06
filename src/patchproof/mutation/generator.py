"""Deterministic mutant generation limited to permitted regions of the CANDIDATE (never baseline/tests)."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from patchproof.mutation.operators import (
    OPERATORS,
    OPERATORS_V11,
    Site,
    apply_site,
    changed_statement_regions,
    enclosing_function_regions,
    find_sites,
)
from patchproof.tools.patching import is_test_path, patch_sha256
from patchproof.verification.models import sha256_text


@dataclass(frozen=True)
class MutantPlan:
    mutant_id: str
    candidate_digest: str
    path: str
    site: Site
    mutated_source: str | None  # None => the splice produced invalid Python
    mutation_digest: str
    invalid_reason: str | None
    suspected_equivalent: bool


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def changed_lines_by_file(patch: str) -> dict[str, set[int]]:
    """New-file line numbers of added lines, per path, parsed from a unified diff."""
    out: dict[str, set[int]] = {}
    cur: str | None = None
    new_ln = 0
    for line in patch.splitlines():
        if line.startswith("+++ "):
            p = line[4:].strip()
            cur = p[2:] if p.startswith("b/") else (None if p == "/dev/null" else p)
            continue
        m = _HUNK.match(line)
        if m:
            new_ln = int(m.group(1))
            continue
        if cur is None or line.startswith(("--- ", "diff ", "index ", "new file")):
            continue
        if line.startswith("+"):
            out.setdefault(cur, set()).add(new_ln)
            new_ln += 1
        elif line.startswith("-"):
            continue
        else:
            new_ln += 1
    return out


def plan_mutants(
    candidate_root: Path,
    patch: str,
    *,
    max_attempts: int,
    seed: int = 0,
    operator_set: str = "v1.0",
) -> list[MutantPlan]:
    """Round-robin over operators, changed-line sites first, in a fully deterministic order."""
    digest = patch_sha256(patch)
    ranked: list[tuple[tuple, str, Site, str]] = []
    for rel, changed in sorted(changed_lines_by_file(patch).items()):
        if not rel.endswith(".py") or is_test_path(rel):
            continue
        f = candidate_root / rel
        if not f.is_file() or f.is_symlink():
            continue
        src = f.read_text("utf-8")
        regions = enclosing_function_regions(src, changed)
        if (
            operator_set == "v1.1"
        ):  # declarative changes (class attributes, module constants) have no function region
            regions += [r for r in changed_statement_regions(src, changed) if r not in regions]
        ops = OPERATORS_V11 if operator_set == "v1.1" else OPERATORS
        seen_tx: set[tuple] = set()
        for lo, hi in regions:
            for site in find_sites(src, region=(lo, hi), operator_set=operator_set):
                key = (rel, site.lineno, site.col, site.end_lineno, site.end_col, site.replacement)
                if operator_set == "v1.1" and key in seen_tx:
                    continue  # identical transformations are deduplicated
                seen_tx.add(key)
                touched = any(site.lineno <= c <= site.end_lineno for c in changed)
                ranked.append(
                    (
                        (
                            0 if touched else 1,
                            ops.index(site.operator),
                            rel,
                            site.lineno,
                            site.col,
                        ),
                        rel,
                        site,
                        src,
                    )
                )
    ranked.sort(key=lambda r: r[0])
    # round-robin by operator so one operator cannot monopolise the small budget
    buckets: dict[str, list[tuple[str, Site, str]]] = {}
    for _, rel, site, src in ranked:
        buckets.setdefault(site.operator, []).append((rel, site, src))
    order = [op for op in (OPERATORS_V11 if operator_set == "v1.1" else OPERATORS) if op in buckets]
    plans: list[MutantPlan] = []
    i = 0
    while len(plans) < max_attempts and any(buckets.values()):
        op = order[(i + seed) % len(order)]
        i += 1
        if not buckets[op]:
            continue
        rel, site, src = buckets[op].pop(0)
        mutated: str | None = apply_site(src, site)
        reason = None
        try:
            ast.parse(mutated)
        except SyntaxError as exc:
            mutated, reason = None, f"syntax error after mutation: {exc.msg}"
        equiv = mutated is not None and ast.dump(ast.parse(mutated)) == ast.dump(ast.parse(src))
        mid = (
            "mut_"
            + sha256_text(
                f"{digest}|{rel}|{site.operator}|{site.lineno}:{site.col}|{site.replacement}"
            )[:12]
        )
        plans.append(
            MutantPlan(
                mid,
                digest,
                rel,
                site,
                mutated,
                sha256_text(mutated or f"INVALID:{mid}"),
                reason,
                equiv,
            )
        )
    return plans
