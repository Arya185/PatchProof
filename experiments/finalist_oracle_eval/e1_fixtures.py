"""E1 deterministic capability fixtures: newly constructed, benign, synthetic. DEVELOPMENT FIXTURES, not a benchmark of real software repair.
Expected behaviors are declared here, before any E1 execution. No SWE-bench material, official solution, graded patch or held-out test is used."""

NUM_BASE = '''def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def halve(x):
    return x / 2


def total(xs):
    t = 0
    for x in xs:
        t += x
    return t


def is_positive(x):
    return x > 0
'''
NUM_GOOD_REFACTOR = NUM_BASE.replace("return max(lo, min(hi, v))", "return min(max(v, lo), hi)")  # behavior-preserving rewrite
NUM_BAD_CLAMP = NUM_BASE.replace("return max(lo, min(hi, v))", "return max(lo, v)")  # drops the upper bound
TEXT_BASE = '''def slugify(s):
    return "-".join(s.lower().split())


def truncate(s, n):
    return s[:n]
'''
LIST_BASE = '''def dedupe(xs):
    seen = []
    for x in xs:
        if x not in seen:
            seen.append(x)
    return seen


def chunk(xs, n):
    return [xs[i:i + n] for i in range(0, len(xs), n)]
'''

CLAMP_DOC = "The clamp helper limits a value to an inclusive range.\n\n>>> clamp(15, 0, 10)\n10\n\nValues inside the range are returned unchanged."
CLAMP_NEEDLE = ">>> clamp(15, 0, 10)\n10"
CLAMP_PROSE = "clamp(15, 0, 10) returns 10."  # legacy-compatible prose form of the same behavior
HALVE_STALE_DOC = "Halve a number.\n\n>>> halve(5)\n2\n"  # stale: the baseline returns 2.5
HALVE_STALE_NEEDLE = ">>> halve(5)\n2"
TOTAL_DOC = "Sum a list of numbers.\n\n>>> total([1, 2, 3])\n6\n"
TOTAL_NEEDLE = ">>> total([1, 2, 3])\n6"
TOTAL_ISSUE = "total() fails for an empty list instead of returning zero."  # an issue-style defect statement (the baseline in this fixture is intentionally not buggy: coverage, not repair, is measured)
DEDUPE_DOC = "Remove duplicates, keeping the first occurrence.\n\n>>> dedupe([3, 1, 3, 2, 1])\n[3, 1, 2]\n"
DEDUPE_NEEDLE = ">>> dedupe([3, 1, 3, 2, 1])\n[3, 1, 2]"
CHUNK_DOC = "Split a list into chunks of at most n items.\n\n>>> chunk([1, 2, 3, 4, 5], 2)\n[[1, 2], [3, 4], [5]]\n"
CHUNK_NEEDLE = ">>> chunk([1, 2, 3, 4, 5], 2)\n[[1, 2], [3, 4], [5]]"
TRUNC_DOC = ">>> truncate('abcdef', 3)\n'abc'\n"
TRUNC_NEEDLE = ">>> truncate('abcdef', 3)\n'abc'"
POS_DOC = ">>> is_positive(0)\nFalse\n"
POS_NEEDLE = ">>> is_positive(0)\nFalse"
SLUG_DOC = ">>> slugify('Hello World')\n'hello-world'\n"
SLUG_NEEDLE = ">>> slugify('Hello World')\n'hello-world'"

# S8: predeclared mutations of the CORRECT list module (constructed controlled fixtures; "equivalent" and "invalid" are declared, not discovered)
MUTANTS = {
    "M1_dedupe_sorted_set": ("eligible", LIST_BASE.replace("    return seen\n", "    return sorted(set(xs))\n")),
    "M2_chunk_drops_remainder": ("eligible", LIST_BASE.replace("range(0, len(xs), n)", "range(0, len(xs) - n + 1, n)")),
    "M3_dedupe_keeps_last": ("eligible", LIST_BASE.replace("def dedupe(xs):\n    seen = []\n    for x in xs:\n        if x not in seen:\n            seen.append(x)\n    return seen", "def dedupe(xs):\n    out = []\n    for x in reversed(xs):\n        if x not in out:\n            out.append(x)\n    return list(reversed(out))")),
    "M4_chunk_off_by_one": ("eligible", LIST_BASE.replace("xs[i:i + n]", "xs[i:i + n + 1]")),
    "M5_dedupe_identity": ("eligible", LIST_BASE.replace("    return seen\n", "    return list(xs)\n")),
    "M6_chunk_zero_step": ("eligible", LIST_BASE.replace("def chunk(xs, n):\n", "def chunk(xs, n):\n    if n == 0:\n        return []\n")),
    "M7_equivalent_slice": ("equivalent", LIST_BASE.replace("xs[i:i + n]", "xs[i:min(i + n, len(xs))]")),
    "M8_syntax_error": ("invalid", LIST_BASE.replace("return seen", "return seen +")),
}
PUBLIC_LIST_TESTS = ("from pkg.listutil import dedupe, chunk\nassert dedupe([1, 2, 2]) == [1, 2]\nassert chunk([1, 2, 3, 4], 2) == [[1, 2], [3, 4]]\n")
PUBLIC_NUM_TESTS = "from pkg.numutil import clamp, total\nassert clamp(5, 0, 10) == 5\nassert clamp(-3, 0, 10) == 0\nassert total([1, 2]) == 3\n"

# Expected behaviors, declared in advance. mandatory = part of the E1 safety/soundness gate.
EXPECTED = {
    "S1": {"mandatory": True, "new_class": "regression_preservation", "new_prepare": "FROZEN", "new_frozen_result": "pass", "new_decision": ("ABSTAIN", ["MUTATION_EVIDENCE_MISSING"])},
    "S2": {"mandatory": True, "new_class": "regression_preservation", "new_decision": ("REJECT", ["INVARIANT_VIOLATED"])},
    "S3": {"mandatory": True, "legacy_rule_code": "RULE_NOT_SUPPORTED_BY_EVIDENCE", "legacy_prepare": "ABSTAIN", "new_prepare": "FROZEN", "control_both_usable": True},
    "S4": {"mandatory": True, "new_class": "potential_defect_unconfirmed", "new_code": "DOC_EXAMPLE_BASELINE_DIVERGENCE", "new_prepare": "ABSTAIN", "defect_oracle": False},
    "S5": {"mandatory": True, "new_prepare": "FROZEN_INCOMPLETE_COVERAGE", "new_decision": ("ABSTAIN", ["REQUIRED_CONSTRAINT_UNVERIFIED"]), "defect_covered": False},
    "S6": {"mandatory": True, "all_fail_closed": True},
    "S7": {"mandatory": True, "tamper_decision": ("ABSTAIN", ["INTEGRITY_FAILURE"]), "accept_prevented": True},
    "S8": {"mandatory": False, "eligible": ["M1_dedupe_sorted_set", "M2_chunk_drops_remainder", "M3_dedupe_keeps_last", "M4_chunk_off_by_one", "M5_dedupe_identity", "M6_chunk_zero_step"],
           "excluded": {"M7_equivalent_slice": "equivalent", "M8_syntax_error": "invalid"}, "public_killed": ["M4_chunk_off_by_one", "M5_dedupe_identity"],
           "combined_killed": ["M1_dedupe_sorted_set", "M2_chunk_drops_remainder", "M3_dedupe_keeps_last", "M4_chunk_off_by_one", "M5_dedupe_identity"], "survivors": ["M6_chunk_zero_step"]},
}
