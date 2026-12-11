"""Phase 9.3 deterministic query construction and relevance labels. No model generation; no repair patches, outcomes or evaluator material. Seeded and reproducible."""

from __future__ import annotations

import ast
import hashlib
import re
import textwrap
from typing import Any

from patchproof.retrieval.chunker import Chunk

SEED = 93
MIN_WORDS, MAX_CHARS = 6, 240
B_KEYWORDS = re.compile(r"\b(returns?|raises?|if|when|whenever|otherwise|only|must|should|default|at least|at most|negative|zero|empty|odd|even|positive|greater|less|unless|exactly|every|any|none)\b", re.I)
MASK = "<MASKED>"
B_MIN_WORDS = 8
PRONOUN_START = re.compile(r"^(This|It|These|They|That|Those|Its)\b")
EXCLUSION_RULES = [
    "target must be a public function/method chunk (name not starting with underscore, not a #part split, no folded duplicates, non-test path)",
    "target docstring must yield a query sentence of 6..240 characters-limited words that contains no doctest prompt, rst directive or code markup",
    "query text (masked, normalized) must be unique across the query set",
    "ambiguous target: the normalized query sentence (unmasked) must occur in exactly one corpus chunk",
    "category B sentence must have >= 8 words, contain a behavior keyword and not start with a pronoun (context-free)",
    "over-masking: at most 2 masked spans and at least 6 remaining words",
    "identifier leakage: after masking, no token of the target's full symbol path (name, Class.name, module stem, file path) may remain",
    "one query per target symbol; category A and B use disjoint targets",
    "target chunk must exist in the corpus (it is selected from it)",
]


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip().lower()


def _doc_sentences(chunk: Chunk) -> list[str] | None:
    src = textwrap.dedent(chunk.content)
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    node = next((n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)), None)
    if node is None:
        return None
    doc = ast.get_docstring(node, clean=True)
    if not doc:
        return None
    prose: list[str] = []
    for para in re.split(r"\n\s*\n", doc):
        p = para.strip()
        if not p or p.startswith((">>>", "..", ":", "Examples", "Parameters", "Returns", "See Also", "References", "Notes", "====", "----")) or ">>>" in p or "::" in p or "`" in p and p.count("`") > 4:
            if p.startswith(("Examples", "Parameters", "See Also", "References")):
                break
            continue
        prose.append(re.sub(r"\s+", " ", p))
    if not prose:
        return None
    sents = []
    for para in prose:
        sents.extend(s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", para) if s.strip())
    return sents


def _mask(sentence: str, chunk: Chunk) -> str:
    short = chunk.symbol.split(".")[-1]
    # masked: the exact function name, the qualified symbol (Class.name), the file path and the dotted module path. NOT masked: the enclosing class name alone or any ordinary technical word.
    forms = {x for x in (short, chunk.symbol, chunk.path, chunk.path.removesuffix(".py").replace("/", ".")) if x and len(x) > 1}
    out = sentence
    for f in sorted(forms, key=len, reverse=True):
        out = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(f)}(?![A-Za-z0-9_])", MASK, out, flags=re.I)
    out = re.sub(r"[`*]", "", out)
    return re.sub(r"(<MASKED>\s*)+", MASK + " ", out).strip()


def _leaks(masked: str, chunk: Chunk) -> bool:
    low = masked.lower()
    short = chunk.symbol.split(".")[-1].lower()
    return bool(short and len(short) > 2 and re.search(rf"(?<![a-z0-9_]){re.escape(short)}(?![a-z0-9_])", low)) or chunk.path.lower() in low


def _rank_key(category: str, chunk_id: str) -> str:
    return hashlib.sha256(f"{SEED}:{category}:{chunk_id}".encode()).hexdigest()


def construct(corpus: list[Chunk]) -> dict[str, Any]:
    norm_contents = [(_norm(c.content), c.chunk_id) for c in corpus]
    cands: list[tuple[Chunk, list[str]]] = []
    stats = {"corpus_chunks": len(corpus), "function_or_method_chunks": 0, "excluded": {}}

    def excl(reason: str) -> None:
        stats["excluded"][reason] = stats["excluded"].get(reason, 0) + 1

    for c in corpus:
        if c.chunk_type not in ("function", "method"):
            continue
        stats["function_or_method_chunks"] += 1
        short = c.symbol.split(".")[-1]
        if short.startswith("_") or "#part" in c.symbol or c.also_at or "tests" in c.path.split("/") or c.path.rsplit("/", 1)[-1].startswith("test_"):
            excl("not_public_or_split_or_duplicate_or_test")
            continue
        sents = _doc_sentences(c)
        if not sents:
            excl("no_prose_docstring")
            continue
        cands.append((c, sents))
    out: dict[str, Any] = {"A": [], "B": []}
    used_targets: set[str] = set()
    seen_query: set[str] = set()
    for cat in ("A", "B"):
        pool = sorted(cands, key=lambda t: _rank_key(cat, t[0].chunk_id))
        for c, sents in pool:
            if c.chunk_id in used_targets:
                continue
            if cat == "A":
                raw = sents[0]
            else:
                raw = next((s for s in sents[1:] if B_KEYWORDS.search(s)), None)
                if raw is None:
                    excl(f"{cat}:no_behavior_sentence")
                    continue
            if cat == "B" and (len(raw.split()) < B_MIN_WORDS or PRONOUN_START.match(raw)):
                excl("B:too_short_or_context_dependent")
                continue
            if len(raw.split()) < MIN_WORDS or len(raw) > MAX_CHARS or ">>>" in raw:
                excl(f"{cat}:length_or_code")
                continue
            masked = _mask(raw, c)
            if _leaks(masked, c):
                excl(f"{cat}:identifier_leakage")
                continue
            body = _norm(masked.replace(MASK, "")).strip()
            if masked.count(MASK) > 2 or len(body.split()) < MIN_WORDS:
                excl(f"{cat}:over_masked")
                continue
            n = _norm(raw)
            holders = [cid for txt, cid in norm_contents if n in txt]
            if holders != [c.chunk_id]:
                excl(f"{cat}:ambiguous_target_sentence_in_{'0' if not holders else 'multiple'}_chunks")
                continue
            qn = _norm(masked)
            if qn in seen_query:
                excl(f"{cat}:duplicate_query")
                continue
            seen_query.add(qn)
            used_targets.add(c.chunk_id)
            out[cat].append({"category": cat, "query": masked, "unmasked_source_sentence": raw, "target_symbol": c.symbol, "relevant_file": c.path, "relevant_span": [c.start_line, c.end_line], "relevant_chunk_ids": [c.chunk_id],
                             "label_justification": "the AST definition whose docstring sentence produced the query (exact-target label); no broader semantic relevance is labelled", "rank_key": _rank_key(cat, c.chunk_id)[:12]})
    return {"seed": SEED, "exclusion_rules": EXCLUSION_RULES, "stats": stats, "A": out["A"], "B": out["B"]}
