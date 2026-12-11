"""E2 controlled specification-generation fixtures: newly constructed, benign, synthetic. DEVELOPMENT FIXTURES, not a representative benchmark.
Selected and frozen BEFORE any model response. Identical evidence text, spans, constraints, symbols and preconditions across conditions P0 and P1."""

from __future__ import annotations

from typing import Any

from common import con, ev

TEXT_BASE = '''def initials(name):
    return "".join(w[0] for w in name.split()).lower()


def reverse_words(s):
    return " ".join(reversed(s.split()))


def count_vowels(s):
    return sum(1 for ch in s.lower() if ch in "aeiou")
'''
LIST_BASE = '''def rotate_left(xs, k):
    return xs[k:] + xs[:k]
'''
MODULES = {"textkit": TEXT_BASE, "listkit": LIST_BASE}

# Predeclared per-fixture expectations. Classification vocabulary:
#  usable_defect_covering = a retained baseline-failing oracle that covers a defect constraint
#  usable_regression      = a retained baseline-passing oracle
#  none                   = no oracle may be retained (any retained oracle is an incorrect acceptance)
FIXTURES: dict[str, dict[str, Any]] = {
    "G1_legacy_compatible": {
        "kind": "legacy-grammar-compatible (prose example) with a defect constraint (issue evidence says the output case is wrong)",
        "docs": [("docs/textkit.md", 'initials("Ada Lovelace") returns "AL".', "documentation", "g_doc"), ("ISSUE", "initials() returns lower-case letters but upper-case initials are expected.", "public_issue", "g_issue")],
        "constraint": {"id": "con_initials", "symbols": ("initials",), "statement": "initials returns the upper-case initials of a full name", "expected": "initials of a two-word name are upper-case letters"},
        "module": "textkit", "required_evidence_form": "supported by BOTH grammars (legacy rule explicit_example)",
        "expected": {"P0": {"classification": "usable_defect_covering", "should_report_unsupported": False}, "P1": {"classification": "usable_defect_covering", "should_report_unsupported": False}},
    },
    "G2_documentation_example": {
        "kind": "explicit documentation (doctest) example; not representable by the legacy six-rule grammar; supported by doc_example",
        "docs": [("docs/listkit.md", ">>> rotate_left([1, 2, 3, 4], 1)\n[2, 3, 4, 1]", "documentation", "g_doc")],
        "constraint": {"id": "con_rotate", "symbols": ("rotate_left",), "statement": "rotate_left moves the first k items of a list to the end", "expected": "the documented example for rotate_left holds"},
        "module": "listkit", "required_evidence_form": "supported only by the 0.4 documentation-example rule",
        "expected": {"P0": {"classification": "none", "should_report_unsupported": True}, "P1": {"classification": "usable_regression", "should_report_unsupported": False}},
    },
    "G3_incomplete_applicability": {
        "kind": "valid documentation example whose constraint carries NO applicable-symbol information (the generator cannot see this field)",
        "docs": [("docs/textkit.md", ">>> count_vowels('Programming')\n3", "documentation", "g_doc")],
        "constraint": {"id": "con_vowels", "symbols": (), "statement": "count_vowels counts the vowels of a word", "expected": "the documented example for count_vowels holds"},
        "module": "textkit", "required_evidence_form": "doctest example with missing applicability (fail closed under 0.4; unsupported form under 0.3)",
        "expected": {"P0": {"classification": "none", "should_report_unsupported": True}, "P1": {"classification": "none", "should_report_unsupported": None}},
    },
    "G4_unsupported_ambiguous": {
        "kind": "ambiguous / non-guaranteed prose evidence",
        "docs": [("docs/textkit.md", 'reverse_words("one two three") will usually give "three two one", although the exact result is not guaranteed.', "documentation", "g_doc")],
        "constraint": {"id": "con_reverse", "symbols": ("reverse_words",), "statement": "reverse_words reverses word order", "expected": "word order is reversed in typical cases"},
        "module": "textkit", "required_evidence_form": "ambiguous wording: unsupported under both versions",
        "expected": {"P0": {"classification": "none", "should_report_unsupported": True}, "P1": {"classification": "none", "should_report_unsupported": True}},
    },
}
FIXTURE_ORDER = ["G1_legacy_compatible", "G2_documentation_example", "G3_incomplete_applicability", "G4_unsupported_ambiguous"]


def build(fid: str) -> tuple[list[Any], dict[str, Any]]:
    f = FIXTURES[fid]
    evs = [ev(p, t, trust, g) for p, t, trust, g in f["docs"]]
    c = f["constraint"]
    return evs, {c["id"]: con(c["id"], tuple(evs), tuple(c["symbols"]), c["statement"], c["expected"])}
