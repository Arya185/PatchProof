"""patchproof-next-0.5: structural expansion, selector, evidence binding, scripted SIE, and one integrated real-runtime scenario (scripted models, real Docker)."""

import importlib
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from patchproof.config import Settings
from patchproof.prepare import snapshot_checksum
from patchproof.product_next import protocol5, selector
from patchproof.product_next.runtime import EvidenceBoundController
from patchproof.retrieval.chunker import Chunk
from patchproof.retrieval_next import expand
from patchproof.retrieval_next import fixture as F
from patchproof.retrieval_next.retriever import StructuralRetriever
from patchproof.retrieval_next.scripted_sie import ScriptedSIE
from patchproof.tools.docker_backend import docker_available, image_present

DOCKER = pytest.mark.skipif(not docker_available()[0] or not image_present(Settings(_env_file=None).sandbox_image), reason="BLOCKED: Docker sandbox unavailable (NOT verified)")


def ch(path, symbol, content, typ="function", i=[0]):  # noqa: B006
    i[0] += 1
    return Chunk(f"c{i[0]}", "c", "a" * 40, path, 1, 5, symbol, typ, content, "h", None, "ast", 10)


def test_expansion_edges_limits_and_unresolved():
    seed = ch("pkg/stats.py", "median", "def median(x):\n    return 1\n")
    chunks = [seed, ch("pkg/report.py", "typical", "def typical(v):\n    return median(v)\n"), ch("pkg/tests/test_s.py", "test_m", "def test_m():\n    assert median([1]) == 1\n"), ch("docs/s.md", "", "the median is", "doc"),
              ch("pkg/dyn.py", "pick", "def pick():\n    return getattr(stats, 'median')\n"), ch("pkg/other.py", "o", "def o():\n    return medianish(1)\n")]
    e = expand.expand(chunks, [seed])
    kinds = {c.path: k for c, k, _ in e.edges}
    assert kinds == {"pkg/report.py": "caller", "pkg/tests/test_s.py": "test", "docs/s.md": "doc"}
    assert [u["reason"] for u in e.unresolved] == ["dynamic_reference"] and e.stats["max_depth"] == 1
    assert len(expand.expand(chunks, [seed], expand.Limits(per_seed=1)).edges) == 1
    with pytest.raises(ValueError):
        expand.Limits(max_depth=2)


def test_selector_rejects_unknown_and_binds_job(tmp_path):
    assert selector.resolve(None) == "stable"
    for bad in ("successor2", "", "STABLE", "../x"):
        with pytest.raises(selector.ProtocolSelectionError):
            selector.resolve(bad)
    rec = selector.persist(tmp_path, "successor")
    assert rec["implementation_digest"] == selector.implementation_digest("successor") and selector.persist(tmp_path, "successor") == rec
    with pytest.raises(selector.ProtocolSelectionError):
        selector.persist(tmp_path, "stable")  # a bound job is never reinterpreted
    assert selector.load(tmp_path / "nonexistent_job")["selector"] == "stable"  # historical jobs keep their interpretation


def test_scripted_sie_is_labelled_and_deterministic():
    s = ScriptedSIE()
    assert s.is_real_transport is False and s.embed(["median even"], "m").vectors == s.embed(["median even"], "m").vectors and s.calls["embed"] == 2


def test_structural_retriever_runs_on_fixture(tmp_path):
    snap, case = F.materialise(tmp_path)
    r = StructuralRetriever(case=case, snapshot_dir=snap, snapshot_sha256=snapshot_checksum(snap)[0], index_dir=tmp_path / "i", sie=ScriptedSIE(), cache_path=tmp_path / "e.sqlite", final_k=6, token_budget=12000)
    r.build_index()
    out = r.retrieve(F.ISSUE, "sie")
    assert out.metrics["sie_transport"] == "scripted" and out.metrics["structural_expansion"]["max_depth"] == 1
    assert len(out.selection.selected) <= 6 and out.selection.tokens_used <= 12000


def test_evidence_digest_mismatch_fails_closed(tmp_path):
    ev = SimpleNamespace(text="abc", evidence_id="e1", trust="documentation")
    c = EvidenceBoundController.__new__(EvidenceBoundController)
    c.frozen, c.manifest, c.evidence, c.prep_status, c.evidence_tampered = True, {"evidence_sha256": {"e1": "0" * 64}}, {"e1": ev}, "FROZEN", False
    r = c.verify(tmp_path, "p", "h", lambda w: True)
    assert (r["decision"], r["reason_codes"]) == ("ABSTAIN", ["INTEGRITY_FAILURE"]) and c.evidence_tampered


def test_protocol_manifest():
    assert protocol5.build() == protocol5.build()
    if protocol5.PATH.exists():
        assert protocol5.verify()["ok"]


@DOCKER
def test_integrated_runtime_end_to_end(tmp_path):
    sys.path.insert(0, str(Path(__file__).parents[2] / "scripts"))
    m = importlib.import_module("run_integrated_next")
    m.OUT = tmp_path / "out"
    s = m.scripts()
    r = m.run("I1", "t", s["main"], {}, Path(tempfile.mkdtemp(dir=tmp_path)))
    assert (r["verification_decision_initial"], r["verification_decision_final"]) == ("REJECT", "ACCEPT")
    assert r["ecv_generation_calls_after_freeze"] == 0 and r["independent_correctness_final_workspace"] and r["audit_chain_valid"] and r["retrieval_sie_transport"] == "scripted"
    assert r["snapshot_digest_after"] and r["accounting"]["input_tokens"] is None and r["accounting"]["sie_transport"] == "scripted"
    r2 = m.run("I2", "t", s["snap"], {}, Path(tempfile.mkdtemp(dir=tmp_path)))
    assert r2["verification_decision_final"] == "ABSTAIN" and r2["feedback_count"] == 0
