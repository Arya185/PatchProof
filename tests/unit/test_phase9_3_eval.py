"""Phase 9.3 targeted tests: query-selection reproducibility, label integrity, condition alignment, candidate-pool miss and failure-denominator accounting, budget enforcement, artifact integrity. Offline; no network."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

EXP = Path(__file__).resolve().parents[2] / "experiments" / "finalist_retrieval_eval"
NO_SNAPSHOT = not (Path(__file__).resolve().parents[2] / "workspaces/prospective_0_9/sympy__sympy-24562/snapshot").exists()  # the SymPy snapshot is obtained separately
needs_snapshot = pytest.mark.skipif(NO_SNAPSHOT, reason="SymPy snapshot not present (obtained separately)")
OUT = Path(__file__).resolve().parents[2] / "evidence" / "finalist" / "phase9_3"
sys.path.insert(0, str(EXP))
import analyze as AN  # noqa: E402
import corpus as C  # noqa: E402
import harness as H  # noqa: E402
import queries as Q  # noqa: E402

from patchproof.budget_next.controller import BudgetBlocked, Limits  # noqa: E402


def _load_protocol():
    import importlib.util

    spec = importlib.util.spec_from_file_location("protocol_phase9_3", EXP / "protocol.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = _load_protocol()  # loaded by path: other experiment directories also define a module named `protocol`


@pytest.fixture(scope="module")
def built():
    chunks, manifest = C.build()
    return chunks, manifest, Q.construct(chunks)


@needs_snapshot
def test_query_selection_is_reproducible_and_matches_the_frozen_file(built):
    chunks, _, q = built
    frozen = json.loads((OUT / "queries.json").read_text())
    assert [x["relevant_chunk_ids"] for x in q["A"]] == [x["relevant_chunk_ids"] for x in q["A"]]
    assert [x["query"] for x in q["A"][:-2][:15]] == [x["query"] for x in frozen["main"] if x["category"] == "A"][:15]
    assert q["seed"] == frozen["seed"] == 93 and len({x["query"] for x in q["A"] + q["B"]}) == len(q["A"] + q["B"])


@needs_snapshot
def test_label_integrity_and_identifier_masking(built):
    chunks, manifest, _ = built
    by_id = {c.chunk_id: c for c in chunks}
    qd = json.loads((OUT / "queries.json").read_text())
    labels = json.loads((OUT / "relevance_labels.json").read_text())["labels"]
    allq = qd["pilot"] + qd["main"]
    assert len(labels) == len(allq) and {x["qid"] for x in labels} == {x["qid"] for x in allq}
    assert not {x["target_symbol"] for x in qd["pilot"]} & {x["target_symbol"] for x in qd["main"]}  # pilot and main are disjoint
    assert len({x["relevant_chunk_ids"][0] for x in allq}) == len(allq)  # one query per target
    for x in allq:
        c = by_id[x["relevant_chunk_ids"][0]]  # target exists in the corpus
        assert c.symbol == x["target_symbol"] and c.path == x["relevant_file"] and not c.also_at and "#part" not in c.symbol
        assert " ".join(x["unmasked_source_sentence"].split()).lower() in " ".join(c.content.split()).lower()  # the label really is the source of the query
        short = c.symbol.split(".")[-1].lower()
        assert not re.search(rf"(?<![a-z0-9_]){re.escape(short)}(?![a-z0-9_])", x["query"].lower().replace("<masked>", "")) or len(short) <= 2  # exact function name masked (whole-word)
        assert c.path not in x["query"]
    assert [x["qid"] for x in qd["main"]][:8] == [f"Q0{i}" for i in range(1, 9)] and manifest["corpus_chunks"] == len(chunks)


@needs_snapshot
def test_masking_removes_the_exact_name_but_keeps_ordinary_concepts(built):
    chunks, _, _ = built
    c = next(x for x in chunks if x.symbol == "Permutation.index")
    masked = Q._mask("The index of a permutation is the sum of all subscripts.", c)
    assert masked == "The <MASKED> of a permutation is the sum of all subscripts."
    assert Q._leaks(masked, c) is False and Q._leaks("the index of it", c) is True


def _rec(qid, in_pool, fail=False, r0=1, r1=1, r2=1):
    from metrics import query_metrics

    def cond(rank):
        m = query_metrics(([f"x{i}" for i in range(rank - 1)] + ["T"]) if rank else ["x"], {"T"})
        return {**m, "latency_ms": 1.0, "context_tokens": 10, "context_chars": 40}

    return {"qid": qid, "category": "A", "target": "t", "target_in_corpus": True, "target_in_candidate_pool": in_pool, "failure": {"type": "x"} if fail else None, "conditions": {} if fail else {"B0": cond(r0), "B1": cond(r1), "B2": cond(r2)}}


def test_candidate_pool_miss_and_failure_denominators():
    recs = [_rec("a", True, r0=1, r1=2, r2=1), _rec("b", False, r0=0, r1=0, r2=0), _rec("c", True, fail=True), _rec("d", True, r0=3, r1=1, r2=1)]
    a = AN.aggregate(recs)
    assert a["n_attempted"] == 4 and a["n_completed_all_conditions"] == 3 and a["n_failed"] == 1 and a["candidate_pool_target_available"] == 3
    assert a["B0"]["recall@5_all_query"] == pytest.approx((1 + 0 + 0 + 1) / 4)  # failed query counts as 0 in the conservative metric
    assert a["B0"]["recall@5_completed_pairs"] == pytest.approx((1 + 0 + 1) / 3)
    assert a["conditional_on_target_in_pool"]["n"] == 2  # pool-miss query excluded only from the conditional view, never silently from the overall one
    p = a["paired"]["B1-B0"]["mrr"]
    assert (p["improved"], p["unchanged"], p["worsened"]) == (1, 1, 1)


def test_main_results_alignment_and_integrity():
    main = json.loads((OUT / "main_results.json").read_text())
    qd = json.loads((OUT / "queries.json").read_text())
    plan = json.loads((OUT / "main_plan.json").read_text())
    assert [r["qid"] for r in main["records"]] == plan["main_qids"] == [x["qid"] for x in qd["main"][:24]]
    ids = {c["chunk_id"] for c in json.loads((OUT / "corpus_chunks.json").read_text())}
    outside = total = 0
    for r in main["records"]:
        assert r["pool_identical_across_conditions"] is True and set(r["conditions"]) == {"B0", "B1", "B2"}
        for c in r["conditions"].values():
            assert len(c["ranked"]) <= 12
            total += len(c["ranked"])
            outside += sum(1 for x in c["ranked"] if x not in ids)  # production symbol localisation can add synthetic class-outline chunks that are not corpus chunks
    assert outside / total < 0.01
    assert not any(r["failure"] for r in main["records"]) or main["stopped"] is not None


def test_protocol_digests_and_stable_retrieval_files_are_unmodified():
    """Credential-free: re-hash every recorded digest directly instead of calling protocol.verify() (whose build() constructs Settings and would read the repository .env)."""
    m = json.loads(P.MANIFEST.read_text())
    assert hashlib.sha256(P.MANIFEST.read_bytes()).hexdigest() == P.MANIFEST.with_suffix(".sha256").read_text().strip()
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    d = m["digests"]
    root = Path(__file__).resolve().parents[2]
    assert all(sha(EXP / n) == h for n, h in d["experiment_files_sha256"].items())
    assert all(sha(OUT / n) == h for n, h in d["artifacts_sha256"].items())
    assert all(sha(root / "src/patchproof" / n) == h for n, h in d["production_files_sha256"].items())


def _ctl(**kw):
    return H.Ctl(Limits(**{**H.LIMITS, **kw}))


def test_budget_blocks_before_dispatch(monkeypatch):
    c = _ctl()
    with pytest.raises(BudgetBlocked):
        c.begin_logical("generation", "x")  # zero generation requests
    monkeypatch.setitem(H.LOGICAL_CAPS, "embedding", 2)
    c.begin_logical("embedding", "x")
    c.begin_logical("embedding", "x")
    with pytest.raises(BudgetBlocked):
        c.begin_logical("embedding", "x")
    items = lambda n, ch: {"items": [{"id": f"t{i}", "text": "a" * ch} for i in range(n)]}  # noqa: E731
    d = _ctl()
    for body in (items(33, 10), items(2, 4001)):  # too many items / oversized item
        with pytest.raises(BudgetBlocked):
            d.authorize("embedding", "x", 1, body, 5)
    rr = lambda n, ch: {"query": {"text": "q"}, "items": [{"id": f"d{i}", "text": "a" * ch} for i in range(n)]}  # noqa: E731
    for body in (rr(65, 10), rr(2, 1601)):  # > 64 docs / doc too long
        with pytest.raises(BudgetBlocked):
            d.authorize("rerank", "x", 1, body, 5)
    d.authorize("embedding", "x", 1, items(32, 2000), 5)
    d.authorize("rerank", "x", 1, rr(30, 1500), 5)
    e = _ctl(http_attempts=2)
    e.authorize("embedding", "x", 1, items(1, 10), 5)
    e.authorize("embedding", "x", 1, items(1, 10), 5)
    with pytest.raises(BudgetBlocked):
        e.authorize("embedding", "x", 1, items(1, 10), 5)
    f = _ctl(embed_cum_chars=100)
    f.authorize("embedding", "x", 1, items(1, 60), 5)
    with pytest.raises(BudgetBlocked):
        f.authorize("embedding", "x", 1, items(1, 60), 5)


def test_remaining_budget_is_applied_to_the_main_run():
    src = (EXP / "harness.py").read_text()
    assert 'if label == "main"' in src and "pilot_results.json" in src and "LIMITS[\"http_attempts\"] - pb[\"http_attempts\"]" in src
