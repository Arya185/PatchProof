"""Unit tests (MOCK transports only; none of these count as live integration)."""

import json

import pytest

from patchproof.agent.actions import (
    ALLOWED_BY_STATE,
    TERMINAL,
    TRANSITIONS,
    ActionParseError,
    State,
    parse_action,
)
from patchproof.agent.controller import parse_pytest
from patchproof.errors import SIEAuthError, SIEError
from patchproof.evidence import EvidenceItem, EvidenceSource, SourceType
from patchproof.evidence.provenance import build_groups
from patchproof.evidence.selector import select_evidence
from patchproof.llm.client import LLMClient, LLMError
from patchproof.retrieval.cache import EmbeddingCache
from patchproof.retrieval.chunker import Chunk, estimate_tokens
from patchproof.retrieval.semantic import RetrievedChunk, embed_with_cache, semantic_rerank
from patchproof.tools.patching import Edit, build_diff, validate_patch_text
from patchproof.tools.reproducer import classify, validate_reproducer
from tests.unit.test_sie_client import FakeResp, FakeSession

C, SHA = "o__r-1", "a" * 40


def chunk(path, symbol, content, cid, ctype="function", start=1, end=5, also=()):
    import hashlib

    return Chunk(
        cid,
        C,
        SHA,
        path,
        start,
        end,
        symbol,
        ctype,
        content,
        hashlib.sha256(content.encode()).hexdigest(),
        None,
        "ast",
        estimate_tokens(content),
        also,
    )


# ---------------------------------------------------------------- semantic pipeline with MOCK SIE
class MockSIE:
    """Deterministic fake client labelled MOCK: vectors derived from text hash."""

    def __init__(self, dim=4, fail_batches_over=None):
        self.dim, self.calls, self.fail_over, self.rerank_calls = dim, [], fail_batches_over, 0

    def embed(self, texts, model, **kw):
        self.calls.append(len(texts))
        if self.fail_over and len(texts) > self.fail_over:
            raise SIEError("too big", kind="http_error", status=413)
        from types import SimpleNamespace

        vecs = [[float((hash(t) >> i) % 7 + 1) for i in range(self.dim)] for t in texts]
        return SimpleNamespace(
            vectors=vecs, meta=SimpleNamespace(latency_ms=5.0, request_id="mock")
        )

    def rerank(self, query, docs, model, **kw):
        from types import SimpleNamespace

        from patchproof.sie.client import RankedItem

        self.rerank_calls += 1
        order = sorted(range(len(docs)), key=lambda i: -len(docs[i]))
        return SimpleNamespace(
            ranking=[RankedItem(i, float(len(docs) - r), r) for r, i in enumerate(order)],
            meta=SimpleNamespace(latency_ms=3.0, request_id="mockr"),
        )


def cache(tmp_path):
    return EmbeddingCache(
        tmp_path / "c.sqlite", provider="sie", model="m", model_version="v", config="c"
    )


def test_embed_with_cache_hits_and_batch_halving(tmp_path):
    c, sie = cache(tmp_path), MockSIE(fail_batches_over=2)
    texts = [f"t{i}" for i in range(5)]
    v1, *_ = embed_with_cache(sie, c, texts, "m", batch_size=4)
    assert len(v1) == 5 and max(sie.calls) > 2 and sie.calls[-1] <= 2  # halved after rejection
    before = len(sie.calls)
    v2, _, reqs, _ = embed_with_cache(sie, c, texts, "m", batch_size=4)
    assert reqs == 0 and len(sie.calls) == before and v2 == v1
    assert c.stats.hits >= 5


def test_semantic_rerank_rejects_wrong_dimension_and_never_substitutes(tmp_path):
    cand = [
        RetrievedChunk(chunk("a.py", "a", "alpha beta", "c1")),
        RetrievedChunk(chunk("b.py", "b", "gamma", "c2")),
    ]
    with pytest.raises(SIEError, match="expected 1024"):
        semantic_rerank(
            MockSIE(dim=4),
            cache(tmp_path),
            "q",
            cand,
            embed_model="m",
            rerank_model="r",
            semantic_top_k=2,
            batch_size=8,
        )


def test_semantic_rerank_orders_and_records(tmp_path):
    cand = [
        RetrievedChunk(chunk("a.py", "a", "short", "c1")),
        RetrievedChunk(chunk("b.py", "b", "much longer content here", "c2")),
    ]
    res = semantic_rerank(
        MockSIE(dim=4),
        cache(tmp_path),
        "q",
        cand,
        embed_model="m",
        rerank_model="r",
        semantic_top_k=2,
        batch_size=8,
        expected_dim=4,
    )
    assert res.items[0].chunk.chunk_id == "c2" and res.items[0].rerank_rank == 0
    assert res.candidate_pool == 2 and res.sie_requests >= 2 and "not exhaustive" in res.design_note
    assert all(r.semantic_score is not None for r in res.items)


# ---------------------------------------------------------------- provenance + selector
def pool():
    texts = {
        "impl1": (
            "sympy/core/symbol.py",
            "Symbol",
            "class Symbol slots dict attribute immutable",
            "function",
        ),
        "impl2": ("sympy/core/basic.py", "Basic", "class Basic slots dict", "function"),
        "test1": (
            "sympy/core/tests/test_symbol.py",
            "test_symbol",
            "def test_symbol(): assert slots",
            "test",
        ),
        "doc1": ("doc/a.rst", "<doc>#part1", "documentation about slots and dict", "doc"),
        "dup1": (
            "sympy/other/symbol_copy.py",
            "Symbol",
            "class Symbol slots dict attribute immutable",
            "function",
        ),
    }
    out = []
    for i, (cid, (path, sym, txt, kind)) in enumerate(texts.items()):
        out.append(
            RetrievedChunk(
                chunk(path, sym, txt, cid, kind),
                bm25_score=10 - i,
                bm25_rank=i,
                rerank_score=1.0 - i * 0.1,
                rerank_rank=i,
            )
        )
    return out


def test_selector_respects_budget_and_item_limit_and_is_deterministic():
    p = pool()
    sel = select_evidence(p, query="slots dict attribute", max_items=3, token_budget=10_000)
    assert len(sel.selected) == 3 and sel.tokens_used <= 10_000
    tiny = select_evidence(p, query="slots dict attribute", max_items=5, token_budget=14)
    assert tiny.tokens_used <= 14 and len(tiny.selected) < 5
    again = select_evidence(pool(), query="slots dict attribute", max_items=3, token_budget=10_000)
    assert [e.chunk_id for e in sel.selected] == [e.chunk_id for e in again.selected]


def test_selector_prefers_coverage_and_penalises_duplicates():
    sel = select_evidence(
        pool(), query="slots dict attribute immutable", max_items=5, token_budget=10_000
    )
    ids = [e.chunk_id for e in sel.selected]
    assert "dup1" not in ids or ids.index("dup1") > ids.index(
        "impl1"
    )  # duplicate never outranks original
    assert {e.category for e in sel.selected[:3]} >= {"implementation", "test"}
    assert all(e.item.selection_reason and e.item.selection_score is not None for e in sel.selected)
    assert any("does not establish independence" in n for n in sel.notes)


def test_duplicate_and_overlap_grouping_with_declared_origin():
    src = lambda p, a, b: EvidenceSource.create(SHA, p, a, b, SourceType.SOURCE_CODE)  # noqa: E731
    a = EvidenceItem.from_text(src("x.py", 1, 10), "same")
    b = EvidenceItem.from_text(src("y.py", 1, 10), "same")
    c = EvidenceItem.from_text(src("x.py", 8, 20), "other")
    d = EvidenceItem.from_text(src("z.py", 1, 5), "unrelated")
    e = EvidenceItem.from_text(src("w.py", 1, 5), "declared")
    groups, m = build_groups(
        [a, b, c, d, e], known_origins={d.evidence_id: "issue", e.evidence_id: "issue"}
    )
    assert m[a.evidence_id] == m[b.evidence_id] == m[c.evidence_id]  # duplicate + overlap chain
    assert m[d.evidence_id] == m[e.evidence_id] != m[a.evidence_id]
    rel = {g.group_id: g.relation for g in groups}
    assert rel[m[a.evidence_id]] == "duplicate" and rel[m[d.evidence_id]] == "declared_origin"


def test_candidate_derived_evidence_requires_version():
    with pytest.raises(ValueError):
        EvidenceSource(
            source_id="s",
            path="p",
            start_line=1,
            end_line=1,
            source_type=SourceType.SOURCE_CODE,
            repo_commit=SHA,
            origin="candidate",
        )
    ok = EvidenceSource(
        source_id="s",
        path="p",
        start_line=1,
        end_line=1,
        source_type=SourceType.SOURCE_CODE,
        repo_commit=SHA,
        origin="candidate",
        candidate_version="v1",
    )
    assert ok.origin == "candidate"


# ---------------------------------------------------------------- LLM client (MOCK transport)
MODELS = {"models": [{"name": "gen", "inputs": ["text"], "outputs": ["tokens"], "capabilities": {"reasoning": {"effort": ["none", "low"]}}},
                     {"name": "emb", "inputs": ["text"], "outputs": ["dense"]}]}  # fmt: skip


def chat_body(content="OK", finish="stop", usage=None):
    return {"model": "gen", "choices": [{"message": {"content": content}, "finish_reason": finish}],
            "usage": usage or {"prompt_tokens": 5, "completion_tokens": 2, "completion_tokens_details": {"reasoning_tokens": 0}, "credits_charged": 1}}  # fmt: skip


def llm(responses, model="gen", **kw):
    sess = FakeSession(responses)
    c = LLMClient(
        api_key="sk-sie-MOCKKEY123456",
        base_url="https://api.superlinked.com",
        model=model,
        session=sess,
        sleep=lambda s: None,
        **kw,
    )
    c.session = sess
    return c


def test_llm_success_parses_usage_and_request_id():
    c = llm(
        [FakeResp(200, MODELS), FakeResp(200, chat_body(), {"X-Trace-ID": "rid9"})],
        reasoning_effort="low",
    )
    r = c.chat([{"role": "user", "content": "hi"}])
    assert (
        r.content == "OK"
        and r.prompt_tokens == 5
        and r.completion_tokens == 2
        and r.credits_charged == 1.0
    )
    assert r.meta.request_id == "rid9" and r.meta.latency_ms >= 0
    method, url, body, headers, _ = c.session.calls[1]
    assert (
        url.endswith("/v1/chat/completions")
        and body["reasoning_effort"] == "low"
        and "sk-sie" not in json.dumps(body)
    )


def test_llm_rejects_non_generation_model_with_explicit_error():
    with pytest.raises(LLMError) as ei:
        llm([FakeResp(200, MODELS)], model="emb").chat([{"role": "user", "content": "x"}])
    assert ei.value.kind == "unsupported_capability"


def test_llm_drops_unsupported_reasoning_field():
    c = llm([FakeResp(200, MODELS), FakeResp(200, chat_body())], reasoning_effort="high")
    c.chat([{"role": "user", "content": "x"}])
    assert "reasoning_effort" not in c.session.calls[1][2]


@pytest.mark.parametrize("body", [{}, {"choices": []}, {"choices": [{"message": "x", "finish_reason": "stop"}]},
                                  {"choices": [{"message": {"content": 5}, "finish_reason": "stop"}]},
                                  {"choices": [{"message": {"content": "x"}}]}])  # fmt: skip
def test_llm_malformed_responses(body):
    with pytest.raises(LLMError) as ei:
        llm([FakeResp(200, MODELS), FakeResp(200, body)]).chat([{"role": "user", "content": "x"}])
    assert ei.value.kind == "malformed_response"


def test_llm_auth_fails_immediately_and_rate_limit_retries():
    with pytest.raises(SIEAuthError):
        llm([FakeResp(200, MODELS), FakeResp(401, {})]).chat([{"role": "user", "content": "x"}])
    c = llm(
        [FakeResp(200, MODELS), FakeResp(429, {}, {"Retry-After": "1"}), FakeResp(200, chat_body())]
    )
    assert c.chat([{"role": "user", "content": "x"}]).content == "OK" and len(c.session.calls) == 3


def test_llm_repr_redacts_key():
    assert "MOCKKEY" not in repr(llm([]))


# ---------------------------------------------------------------- action protocol + state machine
def test_parse_action_variants():
    assert parse_action('```json\n{"action":"read_file","path":"a.py"}\n```').action == "read_file"
    assert parse_action('Sure! {"action":"abstain","reason":"x"}').action == "abstain"


@pytest.mark.parametrize("bad", ["", "no json", "[1]", '{"action":"rm_rf"}', '{"action":"read_file"}',
                                 '{"action":"read_file","path":"a","extra":1}', '{"action":"search","pattern":""}',
                                 '{"action":"propose_patch","edits":[],"rationale":"x"}', "{broken"])  # fmt: skip
def test_invalid_actions_rejected(bad):
    with pytest.raises(ActionParseError):
        parse_action(bad)


def test_state_machine_is_closed_and_terminal_states_are_dead_ends():
    assert all(not TRANSITIONS[s] for s in TERMINAL)
    assert State.PROPOSE_PATCH not in TRANSITIONS[State.INITIALIZE]
    assert State.COMPLETE not in TRANSITIONS[State.RUN_PUBLIC_TESTS]  # must pass through FREEZE
    assert State.APPLY_PATCH not in TRANSITIONS[State.PROPOSE_PATCH]  # must pass POLICY_CHECK
    for st in ALLOWED_BY_STATE.values():
        assert "run_shell" not in st and "evaluate" not in st and "held_out" not in st


def test_allowed_actions_per_state():
    assert "propose_patch" not in ALLOWED_BY_STATE[State.INSPECT]
    assert (
        "create_reproducer" not in ALLOWED_BY_STATE[State.PROPOSE_PATCH]
    )  # reproducer frozen after reproduction


# ---------------------------------------------------------------- pytest parsing / reproducer / patching
def test_parse_pytest_outcomes():
    assert parse_pytest("3 passed in 1s", 0, False)["outcome"] == "passed"
    assert parse_pytest("FAILED a.py::t - x\n1 failed, 2 passed", 1, False) == {
        "outcome": "failed",
        "passed": 2,
        "failed": ["a.py::t"],
        "exit_code": 1,
    }
    assert parse_pytest("", None, True)["outcome"] == "timed_out"
    assert parse_pytest("no tests ran", 5, False)["outcome"] == "not_executed"
    assert parse_pytest("boom", 2, False)["outcome"] == "environment_error"
    assert parse_pytest("", 0, False)["outcome"] == "not_executed"


def test_reproducer_classification_never_trusts_exit_code_alone():
    assert (
        classify(
            1, "", 'Traceback...\n  File "/repro/repro.py", line 3\nAssertionError', False
        ).status
        == "behavioral_failure"
    )
    assert classify(1, "", "ModuleNotFoundError: No module named x", False).status == "import_error"
    assert classify(1, "", "SyntaxError: bad", False).status == "malformed"
    assert classify(None, "", "", True).status == "timeout"
    assert classify(1, "", "ValueError: nope", False).status == "other_error"
    assert classify(0, "", "", False).status == "passes"


@pytest.mark.parametrize("code", ["import subprocess\nassert 1", "import os\nassert 1", "from pathlib import Path\nassert 1",
                                  "assert 1\nopen('x')", "assert 1\neval('1')", "x = 1", "def (:", "", "assert 1\n" + "#" * 30000])  # fmt: skip
def test_unsafe_or_malformed_reproducers_rejected(code):
    with pytest.raises(ValueError):
        validate_reproducer(code)


def test_valid_reproducer_accepted():
    validate_reproducer("import sympy\nassert sympy.Symbol('x').name == 'x'\n")


def snap(tmp_path):
    s = tmp_path / "snap"
    (s / "pkg").mkdir(parents=True)
    (s / "pkg" / "m.py").write_text("def f():\n    return 1\n\n\ndef g():\n    return 2\n")
    return s


def test_build_diff_exact_match_and_validation(tmp_path):
    s = snap(tmp_path)
    d = build_diff(s, [Edit("pkg/m.py", "return 1", "return 10")])
    assert "diff --git a/pkg/m.py b/pkg/m.py" in d and "+    return 10" in d
    assert validate_patch_text(d, s) == ["pkg/m.py"]
    with pytest.raises(ValueError, match="exactly once"):
        build_diff(s, [Edit("pkg/m.py", "return", "x")])
    with pytest.raises(ValueError, match="exactly once"):
        build_diff(s, [Edit("pkg/m.py", "nothere", "x")])
    with pytest.raises(ValueError, match="no change"):
        build_diff(s, [Edit("pkg/m.py", "return 1", "return 1")])
    new = build_diff(s, [Edit("pkg/new.py", "", "x = 1\n")])
    assert "new file mode" in new and "--- /dev/null" in new


def test_build_diff_failure_gives_closest_line_hint(tmp_path):
    s = snap(tmp_path)
    with pytest.raises(ValueError, match=r"closest existing line 2: '    return 1'"):
        build_diff(s, [Edit("pkg/m.py", "  return  1", "return 2")])
    with pytest.raises(ValueError, match="no similar line"):
        build_diff(s, [Edit("pkg/m.py", "zzzzzzzzzz qqqqqqqq", "x")])
    with pytest.raises(ValueError, match="more surrounding lines"):
        build_diff(s, [Edit("pkg/m.py", "return", "x")])
