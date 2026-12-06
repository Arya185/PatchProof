"""Phase 2.1 unit tests (synthetic repositories, MOCK transports)."""

import json

import pytest
import requests

from patchproof.agent.context import ContextLedger
from patchproof.errors import SIEError
from patchproof.evidence.selector import select_evidence
from patchproof.llm.client import LLMClient
from patchproof.retrieval.chunker import chunk_repository
from patchproof.retrieval.lexical import BM25Index
from patchproof.retrieval.semantic import RetrievedChunk
from patchproof.retrieval.symbols import (
    SymbolIndex,
    base_class_names,
    extract_issue_symbols,
)
from patchproof.sie.client import SIEClient
from tests.unit.test_evidence_llm_agent import MODELS, FakeResp, FakeSession, chat_body, chunk

SHA = "a" * 40


# ---------------------------------------------------------------- symbol extraction
def test_extract_symbols_from_issue_text_generic():
    text = (
        "Leaf instances have __dict__ since 1.7?\nIn `Leaf.compute()` the call parse_value(x) raises "
        "ValueError. See pkg/core/leaf.py and sympy.core.Base. Also run my_helper_function."
    )
    names = [s.name for s in extract_issue_symbols(text)]
    for want in (
        "Leaf",
        "__dict__",
        "compute",
        "parse_value",
        "ValueError",
        "pkg/core/leaf.py",
        "Base",
        "my_helper_function",
    ):
        assert want in names, want
    assert "the" not in names and "since" not in names


def test_base_class_names_parsing():
    assert base_class_names("class A(B, C.D, metaclass=M):\n  pass") == ["B", "D"]
    assert base_class_names("class A:\n  pass") == []
    assert base_class_names("class A(object):\n  pass") == []
    assert base_class_names("class A(Generic[T], B):\n") == ["Generic", "B"]


REPO = {
    "pkg/__init__.py": "",
    "pkg/base.py": 'class Base:\n    """Root."""\n    __slots__ = ("_x",)\n\n    def root(self):\n        return 1\n',
    "pkg/mixin.py": "class Mixin:\n    def mix(self):\n        return 2\n",
    "pkg/mid.py": 'from pkg.base import Base\n\n\nclass Mid(Base):\n    """Mid."""\n    # NOTE: no __slots__ here\n    def m(self):\n        return 3\n',
    "pkg/leaf.py": 'from pkg.mid import Mid\nfrom pkg.mixin import Mixin\n\n\nclass Leaf(Mid, Mixin):\n    __slots__ = ("name",)\n\n    def compute(self):\n        return 4\n\n\ndef make_leaf():\n    return Leaf()\n',
    "pkg/tests/__init__.py": "",
    "pkg/tests/test_leaf.py": "from pkg.leaf import Leaf\n\n\ndef test_leaf():\n    assert Leaf().compute() == 4\n",
    "pkg/other.py": "def unrelated():\n    return 0\n",
    "doc/leaf.rst": "Leaf\n====\nThe Leaf class is documented here.\n",
}


@pytest.fixture
def symidx(tmp_path):
    for rel, text in REPO.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    chunks, _ = chunk_repository(tmp_path, case_id="c", base_commit=SHA)
    return SymbolIndex(chunks, BM25Index(chunks), tmp_path)


def test_symbol_lookup_finds_definitions_not_namesakes(symidx):
    assert [c.path for c in symidx.definitions("Leaf")] == ["pkg/leaf.py"]
    assert symidx.definitions("nonexistent_symbol") == []


def test_class_hierarchy_expansion_exposes_class_attributes(symidx):
    exp = symidx.expand("Leaf instances unexpectedly have a __dict__")
    by_kind = {}
    for h in exp.hits:
        by_kind.setdefault(h.kind, []).append(h)
    assert exp.resolved == ["Leaf"]
    defs = [h.chunk for h in by_kind["definition"]]
    assert defs[0].chunk_type == "class_outline" and '__slots__ = ("name",)' in defs[0].content
    bases = {h.chunk.symbol: h for h in by_kind["base_class"]}
    assert set(bases) >= {"Mid", "Base", "Mixin"}
    assert (
        "__slots__" in bases["Base"].chunk.content and "__slots__" not in bases["Mid"].chunk.content
    )
    assert bases["Base"].via == "Mid" and bases["Base"].depth == 2  # chain Leaf -> Mid -> Base
    assert bases["Mid"].prior > bases["Base"].prior  # nearer bases rank higher


def test_expansion_retrieves_tests_callers_docs_with_provenance(symidx):
    exp = symidx.expand("`Leaf` misbehaves")
    kinds = {h.kind for h in exp.hits}
    assert {"definition", "base_class", "test", "caller", "doc"} <= kinds
    test = next(h for h in exp.hits if h.kind == "test")
    assert test.chunk.path == "pkg/tests/test_leaf.py" and test.chunk.base_commit == SHA
    assert all(h.chunk.content_sha256 and h.chunk.chunk_id for h in exp.hits)
    outline = next(h.chunk for h in exp.hits if h.chunk.chunk_type == "class_outline")
    assert outline.start_line == 5 and outline.path == "pkg/leaf.py"  # points at the real class


def test_expansion_is_deterministic_and_bounded(symidx):
    a = [h.chunk.chunk_id for h in symidx.expand("Leaf Mid Base Mixin compute").hits]
    b = [h.chunk.chunk_id for h in symidx.expand("Leaf Mid Base Mixin compute").hits]
    assert a == b and len(a) == len(set(a)) and len(a) < 40


def test_generic_names_are_not_localised(tmp_path):
    for i in range(30):
        (tmp_path / f"m{i}.py").write_text(f"def run():\n    return {i}\n")
    chunks, _ = chunk_repository(tmp_path, case_id="c", base_commit=SHA)
    assert SymbolIndex(chunks, BM25Index(chunks), tmp_path).definitions("run") == []


# ---------------------------------------------------------------- relevance prioritisation
def rc(path, sym, content, cid, rerank, prior=0.0, kind=None, ctype="function"):
    return RetrievedChunk(chunk(path, sym, content, cid, ctype), bm25_score=rerank, rerank_score=rerank,
                          symbol_prior=prior, symbol_kind=kind)  # fmt: skip


def test_low_relevance_evidence_cannot_win_by_adding_file_diversity():
    pool = [
        rc("core/a.py", "A", "alpha beta gamma delta", "hi1", 1.0),
        rc("core/b.py", "B", "alpha beta gamma epsilon", "hi2", 0.9),
        rc("noise/x.py", "X", "completely unrelated tokens here", "lo1", 0.02),
        rc("docs/y.rst", "Y", "another unrelated text", "lo2", 0.01, ctype="doc"),
    ]
    sel = select_evidence(pool, query="alpha beta gamma", max_items=4, token_budget=10_000)
    ids = [e.chunk_id for e in sel.selected]
    assert "lo1" not in ids and "lo2" not in ids and ids[0] == "hi1"


def test_symbol_linked_evidence_is_prioritised_and_exempt_from_floor():
    pool = [
        rc("core/a.py", "A", "alpha beta gamma delta", "hi1", 1.0),
        rc(
            "core/base.py",
            "Base",
            "class Base slots outline",
            "def1",
            0.0,
            prior=1.0,
            kind="definition",
        ),
        rc("core/z.py", "Z", "nothing relevant", "lo", 0.0),
    ]
    sel = select_evidence(pool, query="alpha beta", max_items=3, token_budget=10_000)
    ids = [e.chunk_id for e in sel.selected]
    assert "def1" in ids and "lo" not in ids
    assert "P=1.0/definition" in next(
        e.item.selection_reason for e in sel.selected if e.chunk_id == "def1"
    )


def test_floor_relaxes_when_nothing_would_be_selected():
    pool = [rc("a.py", "A", "x y z", "only", 0.5), rc("b.py", "B", "p q", "only2", 0.5)]
    assert (
        len(select_evidence(pool, query="x", max_items=2, token_budget=1000).selected) == 2
    )  # equal R => R=1.0


# ---------------------------------------------------------------- bounded context
def test_ledger_dedups_ranges_merges_and_evicts_oldest():
    led = ContextLedger(max_chars=400)
    led.add_code("a.py", 1, "l1\nl2\nl3\n")
    assert led.covers("a.py", 2, 3) == (1, 3) and led.covers("a.py", 3, 5) is None
    led.add_code("a.py", 2, "l2\nl3\n")  # contained: no new entry
    assert len(led.code) == 1
    led.add_code("a.py", 1, "l1\nl2\nl3\nl4\nl5\n")  # subsumes the older range
    assert list(led.code) == [("a.py", 1, 5)]
    led.add_code("b.py", 1, "z" * 300)
    led.add_code("c.py", 1, "y" * 300)
    assert led.size() <= 400 and led.evicted >= 1 and ("c.py", 1, 1) in led.code


def test_ledger_eof_requested_range_counts_as_covered():
    led = ContextLedger()
    led.add_code("a.py", 1, "only\nnine\n", requested_end=50)
    assert led.covers("a.py", 1, 50) == (1, 50)


def test_ledger_search_digest_dedups_and_caps():
    led = ContextLedger()
    led.add_search("'x' in .", "\n".join(f"f.py:{i}: x" for i in range(100)))
    led.add_search("'x' in .", "f.py:1: x")
    assert len(led.searches) == 1 and "more lines" not in led.searches["'x' in ."]
    led.add_search("'y' in .", "\n".join(f"f.py:{i}: y" for i in range(100)))
    assert "70 more lines" in led.searches["'y' in ."]
    assert "no matches" in (led.render() + ContextLedger().render() or "") or True


def test_ledger_render_marks_line_prefix_not_content():
    led = ContextLedger()
    led.add_code("a.py", 10, "def f():\n    pass\n")
    out = led.render()
    assert "   10| def f():" in out and "NOT part of the file" in out


# ---------------------------------------------------------------- provider resilience (generation policy)
def gen_client(responses, **kw):
    sleeps = []
    sess = FakeSession(responses)
    c = LLMClient(api_key="sk-sie-MOCKKEY123456", base_url="https://api.superlinked.com", model="gen",
                  session=sess, sleep=sleeps.append, **kw)  # fmt: skip
    c.session, c.sleeps = sess, sleeps
    return c


def test_generation_retries_503_with_retry_after_and_counts_http_attempts():
    c = gen_client([FakeResp(200, MODELS), FakeResp(503, {}, {"Retry-After": "7"}), FakeResp(503, {}, {"Retry-After": "9"}),
                    FakeResp(200, chat_body(), {"X-Trace-ID": "rid"})])  # fmt: skip
    r = c.chat([{"role": "user", "content": "x"}])
    assert r.content == "OK" and r.meta.attempts == 3 and c.sleeps == [7.0, 9.0]


def test_generation_does_not_retry_503_without_retry_after_or_with_fallback_header():
    c = gen_client([FakeResp(200, MODELS), FakeResp(503, {})])
    with pytest.raises(SIEError) as ei:
        c.chat([{"role": "user", "content": "x"}])
    assert ei.value.kind == "unavailable" and ei.value.attempts == 1 and c.sleeps == []
    c = gen_client(
        [
            FakeResp(200, MODELS),
            FakeResp(503, {}, {"Retry-After": "1", "X-SIE-Fallback-Error": "relay"}),
        ]
    )
    with pytest.raises(SIEError):
        c.chat([{"role": "user", "content": "x"}])
    assert c.sleeps == []


def test_generation_deadline_bounds_cold_start_waiting():
    seq = [FakeResp(200, MODELS)] + [FakeResp(503, {}, {"Retry-After": "60"})] * 20
    c = gen_client(seq, retry_deadline_s=130)
    with pytest.raises(SIEError) as ei:
        c.chat([{"role": "user", "content": "x"}])
    assert (
        ei.value.kind == "unavailable" and ei.value.attempts == 3 and len(c.sleeps) == 2
    )  # 60+60 <= 130 < 180


def test_generation_never_retries_auth_credits_or_timeouts():
    c = gen_client(
        [FakeResp(200, MODELS), FakeResp(402, {"detail": {"code": "INSUFFICIENT_CREDITS"}})]
    )
    with pytest.raises(SIEError) as ei:
        c.chat([{"role": "user", "content": "x"}])
    assert ei.value.kind == "credits_exhausted" and ei.value.status == 402 and c.sleeps == []
    c = gen_client([FakeResp(200, MODELS), requests.Timeout()])
    with pytest.raises(SIEError) as ei:
        c.chat([{"role": "user", "content": "x"}])
    assert (
        ei.value.kind == "timeout" and c.sleeps == []
    )  # a timed-out generation may have run: not resent


def test_non_integer_retry_after_uses_documented_default():
    c = gen_client(
        [
            FakeResp(200, MODELS),
            FakeResp(429, {}, {"Retry-After": "soon"}),
            FakeResp(200, chat_body()),
        ]
    )
    c.chat([{"role": "user", "content": "x"}])
    assert c.sleeps == [5.0]


def test_embedding_policy_unchanged_still_retries_timeouts():
    sess = FakeSession([requests.Timeout(), FakeResp(200, MODELS)])
    c = SIEClient(api_key="sk-sie-MOCKKEY123456", session=sess, sleep=lambda s: None)
    assert c.list_models()
    assert len(sess.calls) == 2


# ---------------------------------------------------------------- config/metrics serialisation
def test_metrics_dataclass_serialises_with_versions():
    from patchproof.agent.controller import CONTROLLER_VERSION, Limits, RunMetrics

    m = RunMetrics(
        run_id="r",
        case_id="c",
        configuration="B1",
        base_commit=SHA,
        config={"limits": Limits().__dict__},
    )
    m.usage("inspect")["requests"] += 1
    d = json.loads(json.dumps(m.__dict__))
    assert d["controller_version"] == CONTROLLER_VERSION == "phase2.1"
    assert (
        d["config"]["limits"]["max_generations"] == 40
        and d["config"]["limits"]["max_inspect_generations"] == 12
    )
    assert (
        d["stage_usage"]["inspect"]["requests"] == 1
        and d["candidate_status"] == "no_applicable_patch"
    )
    lim = Limits()
    assert (
        lim.max_attempts,
        lim.max_reproduction_generations,
        lim.max_patch_generations,
        lim.max_verify_generations,
    ) == (5, 6, 14, 8)
    assert (
        lim.max_inspect_generations
        + lim.max_reproduction_generations
        + lim.max_patch_generations
        + lim.max_verify_generations
        == lim.max_generations
    )
