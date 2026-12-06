"""Code-aware tokenizer and a deterministic Okapi BM25 index (no external dependency)."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from patchproof.retrieval.chunker import Chunk

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
STOP = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the this to was were "
    "will with not no if else then self cls def return import pass none true false".split()
)  # fmt: skip


def tokenize(text: str) -> list[str]:
    """Identifiers are emitted whole (lower-cased) plus their snake_case / camelCase parts.

    `Symbol.__dict__` -> symbol, dict (and the dunder token `__dict__`); `nthroot_mod` ->
    nthroot_mod, nthroot, mod.
    """
    out: list[str] = []
    for word in _WORD.findall(text):
        low = word.lower()
        if low not in STOP:
            out.append(low)
        parts: list[str] = []
        for seg in word.split("_"):
            if not seg:
                continue
            parts.extend(m.lower() for m in _CAMEL.findall(seg))
        if len(parts) > 1 or (parts and parts[0] != low):
            out.extend(p for p in parts if p not in STOP and len(p) > 0)
    return out


def chunk_document_text(c: Chunk) -> str:
    # path and symbol are repeated so identifier matches on them weigh more
    return f"{c.path} {c.symbol} {c.symbol} {c.parent_symbol or ''} {c.content}"


@dataclass(frozen=True)
class Scored:
    chunk: Chunk
    score: float
    rank: int


class BM25Index:
    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.doc_len: list[int] = []
        for i, c in enumerate(chunks):
            tf = Counter(tokenize(chunk_document_text(c)))
            self.doc_len.append(sum(tf.values()))
            for term, n in tf.items():
                self.postings[term].append((i, n))
        n_docs = max(1, len(chunks))
        self.avgdl = (sum(self.doc_len) / n_docs) or 1.0
        self.idf = {
            t: math.log(1 + (n_docs - len(p) + 0.5) / (len(p) + 0.5))
            for t, p in self.postings.items()
        }

    def score_text(self, query: str, text: str) -> float:
        """BM25 score of arbitrary text under this index's statistics (used for synthetic chunks)."""
        tf = Counter(tokenize(text))
        dl = sum(tf.values()) or 1
        total = 0.0
        for term, qtf in Counter(tokenize(query)).items():
            idf, n = self.idf.get(term), tf.get(term, 0)
            if idf is None or n == 0:
                continue
            denom = n + self.k1 * (1 - self.b + self.b * dl / self.avgdl)
            total += idf * (n * (self.k1 + 1) / denom) * (1 + math.log(qtf))
        return total

    def search(self, query: str, k: int) -> list[Scored]:
        terms = Counter(tokenize(query))
        scores: dict[int, float] = defaultdict(float)
        for term, qtf in terms.items():
            idf = self.idf.get(term)
            if idf is None:
                continue
            for i, tf in self.postings[term]:
                dl = self.doc_len[i]
                denom = tf + self.k1 * (1 - self.b + self.b * dl / self.avgdl)
                scores[i] += idf * (tf * (self.k1 + 1) / denom) * (1 + math.log(qtf))
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], self.chunks[kv[0]].chunk_id))[:k]
        return [Scored(self.chunks[i], s, r) for r, (i, s) in enumerate(ranked)]
