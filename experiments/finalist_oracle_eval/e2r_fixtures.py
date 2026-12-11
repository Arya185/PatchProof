"""E2-R (post-hoc amendment 1): ONE fixture, G2 re-issued with the approved module named in the constraint statement. Motivation: in E2 every generated specification was rejected at the module stage
because the generator is never shown module identity in these fixtures (a fixture-design defect, not a verifier defect). Everything else is identical to E2/G2."""

from __future__ import annotations

from typing import Any

import e2_fixtures as base
from common import con, ev

MODULES = base.MODULES
FIXTURE_ORDER = ["G2R_documentation_example_module_named"]
FIXTURES: dict[str, dict[str, Any]] = {
    "G2R_documentation_example_module_named": {
        "kind": "G2 re-issued: explicit doctest example; the approved module is named in the constraint statement",
        "docs": base.FIXTURES["G2_documentation_example"]["docs"],
        "constraint": {"id": "con_rotate", "symbols": ("rotate_left",), "statement": "rotate_left (in module pkg.listkit) moves the first k items of a list to the end", "expected": "the documented example for rotate_left holds"},
        "module": "listkit", "required_evidence_form": "supported only by the 0.4 documentation-example rule",
        "expected": base.FIXTURES["G2_documentation_example"]["expected"],
    }
}


def build(fid: str) -> tuple[list[Any], dict[str, Any]]:
    f = FIXTURES[fid]
    evs = [ev(p, t, trust, g) for p, t, trust, g in f["docs"]]
    c = f["constraint"]
    return evs, {c["id"]: con(c["id"], tuple(evs), tuple(c["symbols"]), c["statement"], c["expected"])}
