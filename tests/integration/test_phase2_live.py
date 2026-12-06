"""Phase 2 LIVE integration tests (real SIE retrieval + real generation + historical snapshot).

Skips are BLOCKED (not verified). Paid/expensive tests are opt-in via PATCHPROOF_RUN_PAID=1.
"""

import os

import pytest

from patchproof.config import PROJECT_ROOT, Settings
from patchproof.llm.client import llm_from_settings
from patchproof.prepare import Preparer
from patchproof.registry import load_registry
from patchproof.retrieval.pipeline import Retriever
from patchproof.sie.client import client_from_settings
from tests.conftest import blocked

pytestmark = [pytest.mark.integration]
CASE_ID = "sympy__sympy-20590"
REG = load_registry(PROJECT_ROOT / "cases")


def live_settings() -> Settings:
    s = Settings()
    if s.sie_api_key is None:
        blocked("SIE_API_KEY not configured")
    return s


def retriever(tmp_path, s, live):
    prep = Preparer(s.trusted_dir, s.workspace_dir)
    if not prep.manifest_path(CASE_ID).exists():
        blocked(f"{CASE_ID} not prepared")
    m = prep.verify(REG[CASE_ID])
    return Retriever(
        case=REG[CASE_ID], snapshot_dir=prep.snapshot_dir(CASE_ID), snapshot_sha256=m["snapshot_sha256"],
        index_dir=tmp_path / "index", evaluator_dir=s.evaluator_dir,
        sie=client_from_settings(s) if live else None, cache_path=tmp_path / "cache.sqlite",
        embed_model=s.sie_embed_model, rerank_model=s.sie_rerank_model,
    )  # fmt: skip


def test_historical_index_is_reproducible(tmp_path):
    s = Settings(_env_file=None)
    r1, r2 = retriever(tmp_path / "a", s, False), retriever(tmp_path / "b", s, False)
    m1, m2 = r1.build_index(), r2.build_index()
    assert m1["chunks"] == m2["chunks"] > 10_000
    assert (
        r1.chunks_path.read_text() == r2.chunks_path.read_text()
    )  # byte-identical => reproducible provenance
    assert m1["base_commit"] == REG[CASE_ID].base_commit


@pytest.mark.network
@pytest.mark.live_sie
def test_live_end_to_end_sie_retrieval_with_cache(tmp_path):
    s = live_settings()
    r = retriever(tmp_path, s, True)
    r.build_index()
    q = REG[CASE_ID].problem_statement
    first = r.retrieve(q, "sie")
    m = first.metrics
    assert m["embedding_dim"] == 1024 and m["sie_request_count"] >= 2 and m["cache_misses"] > 0
    assert 1 <= len(first.selection.selected) <= 12 and first.selection.tokens_used <= 12000
    assert all(e.item.rerank_score is not None for e in first.selection.selected)
    second = r.retrieve(q, "sie")
    assert (
        second.metrics["cache_api_calls"] == 0 and second.metrics["cache_hits"] > 0
    )  # caching verified live
    assert [e.chunk_id for e in first.selection.selected] == [
        e.chunk_id for e in second.selection.selected
    ]


@pytest.mark.network
@pytest.mark.live_sie
def test_live_generation_roundtrip():
    s = live_settings()
    llm = llm_from_settings(s)
    assert llm.is_real_transport
    r = llm.chat([{"role": "user", "content": "Reply with exactly: OK"}], max_tokens=64)
    assert "OK" in r.content and r.meta.latency_ms > 0 and r.prompt_tokens


@pytest.mark.network
@pytest.mark.live_sie
def test_live_embedding_model_is_not_accepted_for_generation():
    s = live_settings()
    from patchproof.llm.client import LLMClient, LLMError

    key = s.require_sie().get_secret_value()
    bad = LLMClient(api_key=key, base_url=s.sie_base_url, model=s.sie_embed_model)
    with pytest.raises(LLMError) as ei:
        bad.chat([{"role": "user", "content": "x"}], max_tokens=8)
    assert ei.value.kind == "unsupported_capability"


@pytest.mark.skipif(
    os.environ.get("PATCHPROOF_RUN_PAID") != "1",
    reason="BLOCKED: opt-in paid test (PATCHPROOF_RUN_PAID=1)",
)
@pytest.mark.docker
@pytest.mark.network
def test_live_synthetic_autonomous_repair_with_real_llm(tmp_path):
    """Real LLM, synthetic fixture. Paid; opt-in."""
    from patchproof.agent.controller import RepairAgent
    from tests.agent_fixture import ScriptedLLM, make_env

    s = live_settings()
    env = make_env(tmp_path, [])
    agent = RepairAgent(
        case=env.case, mode="lexical", run_id="live-syn", llm=llm_from_settings(s), retriever=env.agent.retriever,
        executor=env.agent.ex, prep=env.prep, store=env.store, audit=env.audit, limits=env.agent.limits,
    )  # fmt: skip
    m = agent.run()
    assert m.final_state in (
        "COMPLETE",
        "ABSTAIN",
        "FAILED",
    )  # outcome is reported, not asserted as success
    assert not isinstance(agent.llm, ScriptedLLM)
    print(m.final_state, m.termination_reason, m.publicly_verified)
