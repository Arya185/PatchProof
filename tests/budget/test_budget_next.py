"""patchproof-next-budget-0.7: transport-boundary enforcement. Scripted HTTP only. For every blocked request the underlying scripted transport must show ZERO additional calls."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests

from patchproof.budget_next.controller import BudgetBlocked, BudgetController, Limits
from patchproof.budget_next.transport import GuardedLLM, RoleScopedSIE, guard_client
from patchproof.errors import SIEError
from patchproof.llm.client import LLMClient
from patchproof.retrieval.cache import EmbeddingCache
from patchproof.retrieval.semantic import embed_with_cache
from patchproof.sie.client import SIEClient
from tests.budget.scripted_http import EMB, GEN, RER, ScriptedHTTP

EXTRACT = [{"role": "system", "content": "You are the VERIFIER-side analyst of x"}, {"role": "user", "content": "u"}]
VERIFY = [{"role": "system", "content": "You write behavioral counterexample specifications"}, {"role": "user", "content": "u"}]
REPAIR = [{"role": "system", "content": "repair agent"}, {"role": "user", "content": "u"}]


def mk(limits=None, http=None, clock=None, **kw):
    http = http or ScriptedHTTP(**kw)
    ctl = BudgetController(limits or Limits(), **({"clock": clock} if clock else {}))
    raw = LLMClient(api_key="k", base_url="http://scripted.invalid", model=GEN, session=http, sleep=lambda s: None)
    sie = SIEClient(api_key="k", base_url="http://scripted.invalid", session=http, sleep=lambda s: None, backoff_base_s=0.0)
    guard_client(raw._t, ctl)
    guard_client(sie, ctl)
    return ctl, GuardedLLM(raw, ctl, raw), RoleScopedSIE(sie, ctl), http, raw


def blocked(fn, http, reason=None):
    n = len(http.calls)
    with pytest.raises(BudgetBlocked) as e:
        fn()
    assert len(http.calls) == n, "a blocked request reached the transport"
    if reason:
        assert e.value.reason == reason
    assert e.value.kind == "budget"


def test_01_generation_request_21_blocked():
    ctl, llm, sie, http, _ = mk()
    for _ in range(20):
        llm.chat(REPAIR, max_tokens=64)
    blocked(lambda: llm.chat(REPAIR, max_tokens=64), http, "logical_generation_limit")


def test_02_http_attempt_61_blocked_and_metadata_counts():
    ctl, llm, sie, http, _ = mk()
    for _ in range(60):
        sie.list_models(refresh=True)
    assert ctl.s.http == 60 and http.count("/v1/models") == 60
    blocked(lambda: sie.list_models(refresh=True), http, "http_attempt_limit")


def test_03_04_retries_consume_global_budget_and_are_bounded():
    ctl, llm, sie, http, raw = mk()
    assert raw._t.max_retries == 2 and sie._c.max_retries == 2  # default 100 clamped on guarded instances only
    llm.chat(REPAIR, max_tokens=64)  # models + chat = 2
    http.queue = [(503, {"Retry-After": "0"})] * 5
    with pytest.raises(SIEError):
        llm.chat(REPAIR, max_tokens=64)
    assert ctl.s.http_by_kind["generation"] == 1 + 3 and ctl.s.http == 5  # 3 attempts for the failing logical request, all counted
    http.queue = [(503, {"Retry-After": "0"})] * 5  # embedding role: same bound
    n = ctl.s.http
    with pytest.raises(SIEError):
        sie.embed(["a b"], EMB)
    assert ctl.s.http - n <= 4  # capability lookup + <=3 attempts


def test_05_auth_error_not_retried():
    ctl, llm, sie, http, _ = mk()
    llm.chat(REPAIR, max_tokens=64)
    n = ctl.s.http
    http.queue = [(401, {})]
    with pytest.raises(SIEError):
        llm.chat(REPAIR, max_tokens=64)
    assert ctl.s.http == n + 1


def test_06_input_overflow_blocked_before_dispatch():
    ctl, llm, sie, http, _ = mk(Limits(input_tokens=3000))
    llm.chat(REPAIR, max_tokens=64)  # warm-up (capability lookup + one generation)
    big = [{"role": "user", "content": "x" * 5000}]
    blocked(lambda: llm.chat(big, max_tokens=64), http, "input_token_budget")


def test_07_08_09_10_output_reservation_and_reconciliation():
    ctl, llm, sie, http, _ = mk(Limits(output_tokens=100))
    r = llm.chat(REPAIR, max_tokens=8192)
    assert json.loads(json.dumps(http.bodies[-1]))["max_tokens"] == 100  # clamped to the remaining budget and reserved
    used = r.completion_tokens
    assert ctl.s.out_committed == used and ctl.s.out_reserved_open == 0  # 08 reconciled with reported usage
    if 100 - used < 64:
        blocked(lambda: llm.chat(REPAIR, max_tokens=8192), http, "output_token_budget")  # 07
    # 09: usage missing keeps the conservative reservation
    c2, l2, s2, h2, _ = mk(Limits(output_tokens=1000), usage=False)
    l2.chat(REPAIR, max_tokens=300)
    assert c2.s.out_committed == 300 and c2.s.uncertain == 1
    # 10: failed dispatched request keeps the reservation
    c3, l3, s3, h3, _ = mk(Limits(output_tokens=1000))
    l3.chat(REPAIR, max_tokens=64)
    h3.queue = [requests.ConnectionError("boom")]
    before = c3.s.out_committed
    with pytest.raises(SIEError):
        l3.chat(REPAIR, max_tokens=300)
    assert c3.s.out_committed == before + 300 and c3.s.uncertain >= 1


def test_11_12_embedding_and_rerank_share_http_budget():
    ctl, llm, sie, http, _ = mk()
    sie.embed(["alpha beta"], EMB)
    sie.rerank("alpha", ["alpha beta", "gamma"], RER)
    assert ctl.s.http_by_kind["embedding"] == 1 and ctl.s.http_by_kind["rerank"] == 1 and ctl.s.http == ctl.s.http_by_kind["metadata"] + 2 + ctl.s.http_by_kind["generation"]


def test_13_14_oversized_payloads_blocked():
    ctl, llm, sie, http, _ = mk()
    sie.list_models()
    blocked(lambda: sie.embed(["x" * 4001], EMB), http, "embedding_payload_limit")
    blocked(lambda: sie.embed(["a"] * 33, EMB), http, "embedding_batch_limit")
    blocked(lambda: sie.rerank("q", ["d"] * 65, RER), http, "rerank_doc_limit")
    blocked(lambda: sie.rerank("q", ["d" * 1601], RER), http, "rerank_payload_limit")


def test_15_16_18_roles_share_generation_budget_and_verifier_cap():
    ctl, llm, sie, http, _ = mk()
    llm.chat(EXTRACT, max_tokens=64)
    llm.chat(VERIFY, max_tokens=64)
    llm.chat(VERIFY, max_tokens=64)
    assert ctl.s.logical_gen == 3 and ctl.s.role_gen == {"extraction": 1, "verifier": 2}
    blocked(lambda: llm.chat(VERIFY, max_tokens=64), http, "verifier_request_limit")  # 18
    llm.chat(REPAIR, max_tokens=64)  # 17: repair draws from the same, never-reset allowance
    assert ctl.s.logical_gen == 4


def test_19_verifier_generation_after_freeze_blocked(tmp_path):
    from patchproof.ecv_next3.controller3 import FrozenError, SuccessorController

    ctl, llm, sie, http, _ = mk()
    c = SuccessorController(constraints={}, evidence={}, snapshot=tmp_path, workdir=tmp_path / "w", backend=None, llm=llm, case_id="c", base_commit="a" * 40)
    c.frozen = True
    n = len(http.calls)
    with pytest.raises(FrozenError):
        c._chat(VERIFY)
    assert len(http.calls) == n


def test_20_21_credits_soft_target_and_unknown():
    ctl, llm, sie, http, _ = mk(credits=15000.0)
    llm.chat(REPAIR, max_tokens=64)
    blocked(lambda: sie.list_models(refresh=True), http, "credit_soft_target_reached")  # stops ALL roles
    blocked(lambda: llm.chat(REPAIR, max_tokens=64), http, "credit_soft_target_reached")
    c2, l2, s2, h2, _ = mk(credits=None)
    l2.chat(REPAIR, max_tokens=64)
    snap = c2.snapshot()
    assert snap["credits_reported"] is None and snap["credits_unknown_calls"] >= 1 and "financial cap" in snap["credit_note"]


def test_22_23_deadline_and_cancellation():
    t = [0.0]
    ctl, llm, sie, http, _ = mk(clock=lambda: t[0])
    llm.chat(REPAIR, max_tokens=64)
    t[0] = 601.0
    blocked(lambda: llm.chat(REPAIR, max_tokens=64), http, "deadline_exhausted")
    c2, l2, s2, h2, _ = mk()
    l2.chat(REPAIR, max_tokens=64)
    c2.cancel()
    blocked(lambda: l2.chat(REPAIR, max_tokens=64), h2, "cancelled")
    blocked(lambda: s2.list_models(refresh=True), h2, "cancelled")


def test_24_concurrent_reservations_cannot_overspend():
    ctl, llm, sie, http, _ = mk(Limits(http_attempts=10, output_tokens=12_000))
    ok = []

    def one(_):
        try:
            llm.chat(REPAIR, max_tokens=64)
            ok.append(1)
        except SIEError:
            pass

    with ThreadPoolExecutor(16) as ex:
        list(ex.map(one, range(40)))
    assert len(http.calls) <= 10 and ctl.s.http <= 10 and ctl.s.out_reserved_open == 0


def test_25_cache_hits_do_not_consume_http(tmp_path):
    ctl, llm, sie, http, _ = mk()
    cache = EmbeddingCache(tmp_path / "e.sqlite", provider="sie", model=EMB, model_version="v", config="c")
    embed_with_cache(sie, cache, ["alpha beta", "gamma"], EMB, 32)
    n_http, n_calls = ctl.s.http, len(http.calls)
    embed_with_cache(sie, cache, ["alpha beta", "gamma"], EMB, 32)
    assert ctl.s.http == n_http and len(http.calls) == n_calls
    cache.close()


def test_27_unguarded_transport_fails_closed():
    ctl = BudgetController()
    http = ScriptedHTTP()
    raw = LLMClient(api_key="k", base_url="http://scripted.invalid", model=GEN, session=http)
    with pytest.raises(SIEError):
        GuardedLLM(raw, ctl, raw)
    with pytest.raises(SIEError):
        RoleScopedSIE(SIEClient(api_key="k", base_url="http://x.invalid", session=http), ctl)
    # a different controller's guard does not count
    other = BudgetController()
    guard_client(raw._t, other)
    with pytest.raises(SIEError):
        GuardedLLM(raw, ctl, raw)
    # unknown endpoint and unattributed requests are refused at the gate
    ctl2, llm2, sie2, http2, raw2 = mk()
    blocked(lambda: raw2._t.session.request("GET", "http://scripted.invalid/v1/other"), http2, "unknown_endpoint")
    blocked(lambda: raw2._t.session.request("GET", "http://scripted.invalid/v1/models"), http2, "unattributed_request")


def test_28_historical_clients_unchanged():
    ctl, llm, sie, http, _ = mk()
    fresh = LLMClient(api_key="k", base_url="http://x.invalid", model=GEN)
    assert fresh._t.max_retries == 100 and type(fresh._t.session) is requests.Session and fresh.is_real_transport
    real = LLMClient(api_key="k", base_url="http://x.invalid", model=GEN)
    guard_client(real._t, BudgetController())
    assert real.is_real_transport and type(real._t.session) is requests.Session  # guarded real transport stays truthfully real
    assert real._t.session.adapters["https://"].max_retries.total == 0


def test_protocol7_manifest():
    from patchproof.budget_next import protocol7

    assert protocol7.build() == protocol7.build()
    if protocol7.PATH.exists():
        assert protocol7.verify()["ok"]


def _unused():
    return threading, time
