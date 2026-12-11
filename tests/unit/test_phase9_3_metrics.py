"""Phase 9.3 targeted tests: metric arithmetic against hand-calculated values, duplicate handling, paired counts."""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments" / "finalist_retrieval_eval"))
import metrics as M  # noqa: E402


def test_single_target_rank_3():
    m = M.query_metrics(["a", "b", "T", "d", "e", "f"], {"T"})
    assert m["first_relevant_rank"] == 3 and m["recall@5"] == 1.0 and m["recall@10"] == 1.0 and m["precision@5"] == 0.2
    assert math.isclose(m["mrr"], 1 / 3) and math.isclose(m["ndcg@10"], 1 / math.log2(4))


def test_target_beyond_cutoffs_and_absent():
    ids = [f"x{i}" for i in range(11)] + ["T"]
    m = M.query_metrics(ids, {"T"})
    assert m["first_relevant_rank"] == 12 and m["recall@5"] == 0.0 and m["recall@10"] == 0.0 and m["ndcg@10"] == 0.0 and math.isclose(m["mrr"], 1 / 12)
    n = M.query_metrics(["a", "b"], {"T"})
    assert n["first_relevant_rank"] is None and n["mrr"] == 0.0 and n["recall@5"] == 0.0


def test_two_relevant_chunks_hand_calculated():
    m = M.query_metrics(["T1", "x", "T2", "y"], {"T1", "T2"})
    dcg = 1 / math.log2(2) + 1 / math.log2(4)
    idcg = 1 / math.log2(2) + 1 / math.log2(3)
    assert m["recall@5"] == 1.0 and m["precision@5"] == 0.4 and math.isclose(m["ndcg@10"], dcg / idcg) and m["relevant_ranks"] == [1, 3]
    assert M.query_metrics(["T1", "x"], {"T1", "T2"})["recall@5"] == 0.5


def test_duplicate_chunk_ids_are_collapsed_to_first_occurrence():
    m = M.query_metrics(["a", "T", "T", "T", "b"], {"T"})
    assert m["list_length"] == 3 and m["precision@5"] == 0.2 and m["first_relevant_rank"] == 2


def test_paired_counts_and_mean():
    p = M.paired([0.5, 1.0, 0.2, 0.0], [1.0, 1.0, 0.1, 0.0])
    assert p["n"] == 4 and p["improved"] == 1 and p["unchanged"] == 2 and p["worsened"] == 1 and math.isclose(p["mean_difference"], (0.5 - 0.1) / 4)
    assert M.median([3.0, 1.0, 2.0]) == 2.0 and M.median([1.0, 2.0]) == 1.5 and M.median([]) is None and M.mean([]) is None
