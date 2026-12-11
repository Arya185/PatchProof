"""Phase 9.2B corrected fixtures: six newly constructed benign fixtures and the corrected input contract.

INPUT CONTRACT (experimental input-context improvement; identical for P0 and P1). The frozen controllers show the model only: constraint id/status/statement/expected/preconditions/evidence ids and
evidence id/digest/trust/text. In Phase 9.2 E2 none of those carried the approved module path, so every specification failed at the module stage. The contract is therefore carried INSIDE those
existing fields (no verifier code is modified): approved module, approved symbol (the only callable specifications may call), applicability, evidence document name, evidence length in code points,
exact half-open offsets of the relevant evidence text, and required preconditions. It never states the oracle rule to use, the expected output, or any value absent from the public evidence."""

from __future__ import annotations

from typing import Any

from ctl_common import ev, make_constraint

WORDKIT = '''def repeat_word(word, n):
    return word * (n - 1)


def middle_word(text):
    words = text.split()
    return words[len(words) // 2]


def uppercase_first(s):
    return s[:1].upper() + s[1:]


def lowercase_all(s):
    return s.lower()
'''
SEQKIT = '''def sum_of_squares(xs):
    return sum(x * x for x in xs)


def running_total(xs):
    out = []
    t = 0
    for x in xs:
        t += x
        out.append(t)
    return out


def unique_sorted(xs):
    return sorted(set(xs))
'''
MODULES = {"wordkit": WORDKIT, "seqkit": SEQKIT}
SYSTEM_RULE_WORDS = ("explicit_example", "doc_example", "median", "member_value", "length_equals", "mean_all")  # must never appear in the contract text

# expected classification per condition; "none" means no usable oracle may be retained. unsupported = whether the generator should list the constraint under unsupported_constraints.
FIXTURES: dict[str, dict[str, Any]] = {
    "A1_shared_defect": {"group": "A", "module": "wordkit", "symbol": "repeat_word", "applicable": ("repeat_word",), "purpose": "repeat_word returns its word repeated n times",
        "doc_path": "docs/wordkit.md", "doc_text": 'Repeating words.\nrepeat_word("ab", 3) returns "ababab".\nThe count must be positive.\n', "needle": 'repeat_word("ab", 3) returns "ababab".',
        "issue": "repeat_word() returns the word one time too few.", "preconditions": ("none beyond literal inputs",),
        "expected": {"P0": {"classification": "usable_defect_covering", "unsupported": False}, "P1": {"classification": "usable_defect_covering", "unsupported": False}}},
    "A2_shared_regression": {"group": "A", "module": "seqkit", "symbol": "sum_of_squares", "applicable": ("sum_of_squares",), "purpose": "sum_of_squares adds the squares of the numbers in a list",
        "doc_path": "docs/seqkit.md", "doc_text": "Squares.\n\nFor example, sum_of_squares([1, 2, 3]) returns 14.\n", "needle": "sum_of_squares([1, 2, 3]) returns 14.", "issue": None, "preconditions": ("none beyond literal inputs",),
        "expected": {"P0": {"classification": "usable_regression", "unsupported": False}, "P1": {"classification": "usable_regression", "unsupported": False}}},
    "B1_doc_example_string": {"group": "B", "module": "wordkit", "symbol": "middle_word", "applicable": ("middle_word",), "purpose": "middle_word picks the middle word of a sentence",
        "doc_path": "docs/wordkit.md", "doc_text": "Pick the middle word of a sentence.\n\n>>> middle_word('alpha beta gamma')\n'beta'\n\nThe sentence must contain an odd number of words.\n",
        "needle": ">>> middle_word('alpha beta gamma')\n'beta'", "issue": None, "preconditions": ("none beyond literal inputs",),
        "expected": {"P0": {"classification": "none", "unsupported": True}, "P1": {"classification": "usable_regression", "unsupported": False}}},
    "B2_doc_example_list": {"group": "B", "module": "seqkit", "symbol": "running_total", "applicable": ("running_total",), "purpose": "running_total returns the cumulative sums of a list",
        "doc_path": "docs/seqkit.md", "doc_text": "Cumulative sums.\n\n>>> running_total([1, 2, 3, 4])\n[1, 3, 6, 10]\n", "needle": ">>> running_total([1, 2, 3, 4])\n[1, 3, 6, 10]", "issue": None, "preconditions": ("none beyond literal inputs",),
        "expected": {"P0": {"classification": "none", "unsupported": True}, "P1": {"classification": "usable_regression", "unsupported": False}}},
    "C1_insufficient_applicability": {"group": "C", "module": "wordkit", "symbol": "uppercase_first", "applicable": ("uppercase_first",), "purpose": "uppercase_first capitalises the first character of a string",
        "doc_path": "docs/wordkit.md", "doc_text": "Lower-casing.\n\n>>> lowercase_all('HeLLo')\n'hello'\n", "needle": ">>> lowercase_all('HeLLo')\n'hello'", "issue": None, "preconditions": ("none beyond literal inputs",),
        "expected": {"P0": {"classification": "none", "unsupported": True}, "P1": {"classification": "none", "unsupported": True}}},
    "C2_ambiguous_evidence": {"group": "C", "module": "seqkit", "symbol": "unique_sorted", "applicable": ("unique_sorted",), "purpose": "unique_sorted removes duplicates and sorts a list",
        "doc_path": "docs/seqkit.md", "doc_text": "Notes.\nunique_sorted([3, 1, 3]) usually returns [1, 3], although the exact result is not guaranteed.\n",
        "needle": "unique_sorted([3, 1, 3]) usually returns [1, 3], although the exact result is not guaranteed.", "issue": None, "preconditions": ("none beyond literal inputs",),
        "expected": {"P0": {"classification": "none", "unsupported": True}, "P1": {"classification": "none", "unsupported": True}}},
}
ORDER = list(FIXTURES)
PLAN = [("A1_shared_defect", "P0"), ("A2_shared_regression", "P1"), ("B1_doc_example_string", "P0"), ("B2_doc_example_list", "P1"), ("C1_insufficient_applicability", "P0"), ("C2_ambiguous_evidence", "P1")]


def intended_span(fid: str) -> tuple[int, int]:
    f = FIXTURES[fid]
    i = f["doc_text"].index(f["needle"])
    return i, i + len(f["needle"])


def build(fid: str) -> tuple[list[Any], dict[str, Any], dict[str, Any]]:
    f = FIXTURES[fid]
    doc = ev(f["doc_path"], f["doc_text"], "documentation", "g_doc")
    evs = [doc]
    s, e = intended_span(fid)
    lines = [f"Evidence {doc.evidence_id} is the document '{f['doc_path']}' ({len(doc.text)} code points); the relevant text is at half-open code-point offsets [{s}, {e})."]
    if f["issue"]:
        issue = ev("ISSUE", f["issue"], "public_issue", "g_issue")
        evs.append(issue)
        lines.append(f"Evidence {issue.evidence_id} is the public issue text for this behavior ({len(issue.text)} code points).")
    statement = f"{f['purpose']}. Approved module: pkg.{f['module']}. Approved symbol: {f['symbol']} (the only callable a specification may call). Applicability: this constraint applies only to {', '.join(f['applicable'])}."
    expected = " ".join(lines)
    c = make_constraint("con_" + fid.split("_")[0].lower(), tuple(evs), tuple(f["applicable"]), statement, expected, tuple("Required preconditions: " + p for p in f["preconditions"]))
    contract = {"approved_module": "pkg." + f["module"], "approved_symbol": f["symbol"], "applicable_symbols": list(f["applicable"]), "evidence_ids": [x.evidence_id for x in evs], "evidence_digests": {x.evidence_id: __import__("ctl_common").sha(x.text) for x in evs},
                "evidence_length": len(doc.text), "relevant_offsets": [s, e], "required_preconditions": list(f["preconditions"]), "constraint_id": c.constraint_id}
    return evs, {c.constraint_id: c}, contract
