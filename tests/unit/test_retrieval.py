import numpy as np
import pytest

from patchproof.errors import SIEError
from patchproof.retrieval.cache import EmbeddingCache, input_hash
from patchproof.retrieval.chunker import (
    MAX_CHUNK_LINES,
    chunk_python_source,
    chunk_repository,
    chunk_text_source,
)
from patchproof.retrieval.lexical import BM25Index, tokenize
from patchproof.retrieval.pipeline import retrieval_quality
from patchproof.retrieval.semantic import cosine_similarities

C, SHA = "o__r-1", "a" * 40

SRC = '''"""Module doc."""
import os

X = 1


def top(a, b):
    """Add."""
    return a + b


class Outer:
    """Outer doc."""

    attr = 3

    def method(self):
        return 1

    class Inner:
        def deep(self):
            return 2


async def acoro():
    return 1


def test_something():
    assert True
'''


def chunks():
    return chunk_python_source(C, SHA, "pkg/mod.py", SRC)


def by_symbol():
    return {c.symbol: c for c in chunks()}


def test_ast_extracts_functions_classes_methods_nested_async_tests():
    s = by_symbol()
    assert {
        "top",
        "Outer",
        "Outer.method",
        "Outer.Inner",
        "Outer.Inner.deep",
        "acoro",
        "test_something",
    } <= set(s)
    assert s["top"].chunk_type == "function" and s["Outer.method"].chunk_type == "method"
    assert (
        s["test_something"].chunk_type == "test"
        and s["Outer.Inner.deep"].parent_symbol == "Outer.Inner"
    )
    assert all(c.parser == "ast" for c in chunks())


def test_line_ranges_are_exact():
    lines = SRC.splitlines(keepends=True)
    for c in chunks():
        assert "".join(lines[c.start_line - 1 : c.end_line]) == c.content
    top = by_symbol()["top"]
    assert SRC.splitlines()[top.start_line - 1].startswith("def top")


def test_chunk_metadata_complete_and_ids_deterministic():
    a, b = chunks(), chunks()
    assert [c.chunk_id for c in a] == [c.chunk_id for c in b]
    assert len({c.chunk_id for c in a}) == len(a)
    c = a[0]
    assert c.case_id == C and c.base_commit == SHA and c.path == "pkg/mod.py" and c.est_tokens > 0
    import hashlib

    assert c.content_sha256 == hashlib.sha256(c.content.encode()).hexdigest()
    other = chunk_python_source(C, "b" * 40, "pkg/mod.py", SRC)
    assert other[0].chunk_id != a[0].chunk_id


def test_oversized_function_split_keeps_parent():
    body = "".join(f"    x{i} = {i}\n" for i in range(300))
    cs = chunk_python_source(C, SHA, "big.py", "def huge():\n" + body)
    parts = [c for c in cs if c.symbol.startswith("huge#part")]
    assert len(parts) > 1 and all(c.parent_symbol == "huge" for c in parts)
    assert all(c.end_line - c.start_line + 1 <= MAX_CHUNK_LINES for c in parts)
    assert parts[0].start_line == 1 and parts[-1].end_line == 301


def test_historical_syntax_falls_back_to_labelled_windows():
    cs = chunk_python_source(C, SHA, "old.py", "print 'py2'\nexec 'x' in d\n" * 3)
    assert cs and all(c.parser == "line_fallback" and c.chunk_type == "line_window" for c in cs)


def test_text_chunks():
    cs = chunk_text_source(C, SHA, "doc/a.rst", "line\n" * 100)
    assert len(cs) == 3 and all(c.parser == "text" and c.chunk_type == "doc" for c in cs)


def test_repository_walk_skips_ineligible_and_dedupes(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("def f():\n    return 1\n")
    (tmp_path / "pkg" / "b.py").write_text("def f():\n    return 1\n")  # identical content
    for d in (".git", "__pycache__", "build", ".venv"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "x.py").write_text("def hidden():\n    pass\n")
    (tmp_path / ".env").write_text("K=1")
    (tmp_path / "bin.py").write_bytes(b"\0\1\2")
    (tmp_path / "huge.py").write_text("x = 1\n" * 300_000)
    outside = tmp_path.parent / "outside_target.py"
    outside.write_text("def leaked():\n    pass\n")
    (tmp_path / "link.py").symlink_to(outside)
    (tmp_path / "evaluator_private").mkdir()
    (tmp_path / "evaluator_private" / "p.py").write_text("def secret():\n    pass\n")
    cs, stats = chunk_repository(tmp_path, case_id=C, base_commit=SHA)
    syms = {c.symbol for c in cs}
    assert "hidden" not in syms and "leaked" not in syms and "secret" not in syms
    assert stats["duplicates_folded"] == 1 and stats["files_skipped"] >= 2
    f = next(c for c in cs if c.symbol == "f")
    assert f.also_at  # provenance of the folded duplicate is preserved
    assert [c.chunk_id for c in cs] == [
        c.chunk_id for c in chunk_repository(tmp_path, case_id=C, base_commit=SHA)[0]
    ]


# ---------------------------------------------------------------- tokenizer / BM25
def test_tokenizer_handles_snake_camel_dotted_and_errors():
    t = tokenize(
        "nthroot_mod getUserName Symbol.__dict__ AttributeError: 'Symbol' object has no attribute"
    )
    for want in (
        "nthroot_mod",
        "nthroot",
        "mod",
        "getusername",
        "get",
        "user",
        "name",
        "symbol",
        "__dict__",
        "dict",
        "attributeerror",
        "attribute",
        "error",
    ):
        assert want in t, want


def mk(path, symbol, content, cid):
    from patchproof.retrieval.chunker import Chunk, estimate_tokens

    return Chunk(
        cid,
        C,
        SHA,
        path,
        1,
        1,
        symbol,
        "function",
        content,
        input_hash(content),
        None,
        "ast",
        estimate_tokens(content),
    )


def test_bm25_ranks_relevant_first_and_is_deterministic():
    docs = [
        mk("a.py", "alpha", "def alpha(): return nthroot_mod(1, 2, 3)", "c1"),
        mk("b.py", "beta", "def beta(): return unrelated + thing", "c2"),
        mk("c.py", "gamma", "def gamma(): pass  # nthroot mod root", "c3"),
    ]
    idx = BM25Index(docs)
    r1 = idx.search("nthroot_mod missing root", 3)
    assert r1[0].chunk.chunk_id in {"c1", "c3"} and r1[-1].chunk.chunk_id != "c2" or len(r1) == 2
    assert [(x.chunk.chunk_id, x.score) for x in r1] == [
        (x.chunk.chunk_id, x.score) for x in idx.search("nthroot_mod missing root", 3)
    ]
    assert idx.search("zzzzqq", 3) == []


# ---------------------------------------------------------------- cosine
def test_cosine_correct_and_validated():
    q = np.array([1.0, 0.0])
    m = np.array([[1.0, 0.0], [0.0, 1.0], [-1.0, 0.0]])
    assert np.allclose(cosine_similarities(q, m), [1.0, 0.0, -1.0])
    with pytest.raises(SIEError, match="dimension"):
        cosine_similarities(q, np.array([[1.0, 0.0, 0.0]]))
    with pytest.raises(SIEError, match="zero-norm"):
        cosine_similarities(q, np.array([[0.0, 0.0]]))
    with pytest.raises(SIEError, match="zero-norm"):
        cosine_similarities(np.array([0.0, 0.0]), m)
    with pytest.raises(SIEError, match="non-finite"):
        cosine_similarities(q, np.array([[float("nan"), 1.0]]))


# ---------------------------------------------------------------- cache
def mkcache(path, model="m", version="v1", config="c"):
    return EmbeddingCache(path, provider="sie", model=model, model_version=version, config=config)


def test_cache_hit_miss_and_invalidation(tmp_path):
    p = tmp_path / "e.sqlite"
    c = mkcache(p)
    assert c.get("hello") is None and c.stats.misses == 1
    c.put_many([("hello", [0.1, 0.2, 0.3])])
    assert (
        c.get("  hello \r\n") == pytest.approx([0.1, 0.2, 0.3]) and c.stats.hits == 1
    )  # normalised key
    c.close()
    assert mkcache(p, model="other").get("hello") is None  # model change invalidates
    assert mkcache(p, version="v2").get("hello") is None  # version change invalidates
    assert mkcache(p, config="d").get("hello") is None  # config change invalidates
    assert mkcache(p).get("hello") is not None  # persisted


def test_cache_rejects_bad_vectors_and_drops_corrupt_rows(tmp_path):
    c = mkcache(tmp_path / "e.sqlite")
    with pytest.raises(ValueError):
        c.put_many([("a", [float("nan")])])
    with pytest.raises(ValueError):
        c.put_many([("a", [])])
    c.put_many([("ok", [1.0, 2.0])])
    c.db.execute(
        "UPDATE embeddings SET vector = ? WHERE content_sha256 = ?", (b"\x00\x01", input_hash("ok"))
    )
    assert c.get("ok") is None and c.stats.corrupt_entries_dropped == 1 and c.count() == 0


def test_corrupt_database_is_quarantined_and_recreated(tmp_path):
    p = tmp_path / "e.sqlite"
    p.write_bytes(b"this is not a sqlite database" * 100)
    c = mkcache(p)
    assert c.stats.db_recreated and any(x.name.startswith("e.corrupt-") for x in tmp_path.iterdir())
    c.put_many([("x", [1.0])])
    assert c.get("x") == [1.0]


def test_cache_holds_no_credentials(tmp_path):
    c = mkcache(tmp_path / "e.sqlite")
    c.put_many([("text", [0.5])])
    cols = {r[1] for r in c.db.execute("PRAGMA table_info(embeddings)")}
    assert cols == {
        "provider",
        "model",
        "model_version",
        "content_sha256",
        "config",
        "dim",
        "vector",
        "created_at",
    }


# ---------------------------------------------------------------- quality metrics (synthetic labels)
def test_retrieval_quality_metrics():
    q = retrieval_quality(["a", "b", "c", "d"], {"b", "d"}, 2)
    assert q == {"recall@k": 0.5, "precision@k": 0.5, "mrr": 0.5}
    assert retrieval_quality(["x"], {"b"}, 1) == {"recall@k": 0.0, "precision@k": 0.0, "mrr": 0.0}
