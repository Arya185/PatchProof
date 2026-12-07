"""Machine-readable capability registry for counterexample specifications.

Derived from the objects that actually enforce support (pydantic schema, static validator limits and
the trusted runner's tables) instead of a hand-maintained list. `registry()` cross-checks the schema
against the runner and raises if they disagree, so the prompt can never advertise an operation the
runner cannot execute.
"""

from __future__ import annotations

import importlib.util
import json
from functools import lru_cache
from typing import Any, get_args

from patchproof.verification import counterexamples as cx
from patchproof.verification.models import (
    OracleKind,
    PreconditionCheck,
    Relation,
    RelationKind,
    TestCategory,
    sha256_text,
)

REGISTRY_VERSION = "capabilities-1.0"

# What the runner can NOT do (stated so the generator skips such constraints instead of inventing them).
UNSUPPORTED = (
    "inputs that are not JSON literals (no constructing symbolic objects, matrices, custom class instances or callables)",
    "context managers, assumptions or global-state setup around a call",
    "arbitrary Python expressions, lambdas, eval/exec, dynamic imports or generated code",
    "file, network, subprocess or environment access",
    "mathematical equality of symbolic expressions (only literal equality of the observed value)",
    "comparing a result with the output of the function under test",
)

# relation kind -> fields it needs (documentation for the model; field names are validated against Relation)
RELATION_FIELDS: dict[str, tuple[str, ...]] = {
    "equals": ("expected",), "not_equals": ("expected",), "contains": ("expected",), "in_set": ("expected(list<=20)",),
    "type_is": ("expected(type name)",), "length_equals": ("expected(int)",), "raises": ("exception",),
    "no_attribute": ("name",), "has_attribute": ("name",), "is_sorted": (), "all_distinct": (),
    "idempotent": ("exactly one bounded input",), "metamorphic": ("transform", ">=1 input (2 for swap_first_two)"),
    "bounded_oracle": ("vary_arg", "lo", "hi", "oracle"),
}  # fmt: skip


def _load_runner() -> Any:
    spec = importlib.util.spec_from_file_location("_ecv_runner_registry", cx.RUNNER_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class RegistryMismatch(RuntimeError):
    pass


def check_against_runner(reg: dict[str, Any]) -> list[str]:
    """Return mismatches between the schema-derived registry and the trusted runner (empty = consistent)."""
    runner = _load_runner()
    bad: list[str] = []
    src = cx.RUNNER_PATH.read_text("utf-8")
    for kind in reg["relation_kinds"]:
        if f'"{kind}"' not in src:
            bad.append(f"relation {kind} not handled by runner")
    for name, table in (
        ("post_transforms", runner.POST),
        ("bounded_oracles", runner.ORACLES),
        ("arg_transforms", runner.ARG_TRANSFORMS),
        ("exceptions", runner.EXCEPTIONS),
    ):
        if sorted(reg[name]) != sorted(table):
            bad.append(f"{name}: registry {sorted(reg[name])} != runner {sorted(table)}")
    for t in reg["result_types"]:
        if t not in runner.TYPES:
            bad.append(f"result type {t} not in runner")
    if set(reg["exceptions"]) != set(cx.EXCEPTIONS):
        bad.append("validator exception allow-list differs from runner")
    return bad


@lru_cache(maxsize=1)
def registry() -> dict[str, Any]:
    runner = _load_runner()
    rel_fields = Relation.model_fields
    reg: dict[str, Any] = {
        "version": REGISTRY_VERSION,
        "relation_kinds": list(get_args(RelationKind)),
        "relation_requirements": {k: list(v) for k, v in RELATION_FIELDS.items()},
        "relation_fields": sorted(rel_fields),
        "post_transforms": sorted(runner.POST),
        "bounded_oracles": sorted(runner.ORACLES),
        "arg_transforms": sorted(runner.ARG_TRANSFORMS),
        "exceptions": sorted(runner.EXCEPTIONS),
        "result_types": sorted(runner.TYPES),
        "test_categories": list(get_args(TestCategory)),
        "oracle_kinds": list(get_args(OracleKind)),
        "precondition_checks": list(get_args(PreconditionCheck.model_fields["kind"].annotation)),
        "input_value_types": ["null", "bool", "int", "float", "str", "list", "dict", 'tuple via {"$tuple":[...]}'],
        "limits": {
            "max_tests": 8, "max_specs_parsed": cx.MAX_TESTS, "max_inputs": 12, "max_int_abs": cx.MAX_INPUT_INT,
            "max_string": cx.MAX_INPUT_STRING, "max_list": cx.MAX_INPUT_LIST, "max_dict": cx.MAX_INPUT_DICT,
            "max_depth": cx.MAX_JSON_DEPTH, "execution_timeout_s_max": 10, "bounded_oracle_values_max": cx.MAX_BOUNDED_ORACLE_SPAN + 1,
        },
        "callable_forms": ["function or class defined/imported at module top level, called with literal args/kwargs", "then_member: attribute or method of the call result"],
        "unsupported": list(UNSUPPORTED),
    }  # fmt: skip
    bad = check_against_runner(reg)
    if bad:
        raise RegistryMismatch("; ".join(bad))
    return reg


def registry_digest() -> str:
    return sha256_text(json.dumps(registry(), sort_keys=True, separators=(",", ":")))


GENERIC_EXAMPLES = (
    '{"test_id":"t1_docs_literal","constraint_id":"con_...","evidence_ids":["ev_..."],"test_category":"equality",'
    '"approved_module":"pkg.mod","approved_symbol":"clamp","bounded_inputs":[15,0,10],'
    '"expected_relation":{"kind":"equals","expected":10},"oracle_kind":"DOCUMENTED_LITERAL",'
    '"oracle_evidence_ids":["ev_..."],"oracle_derivation":"<verbatim text copied from that evidence>"}',
    '{"test_id":"t2_raises","constraint_id":"con_...","evidence_ids":["ev_..."],"test_category":"exception",'
    '"approved_module":"pkg.mod","approved_symbol":"parse_port","bounded_inputs":["-1"],'
    '"expected_relation":{"kind":"raises","exception":"ValueError"},"oracle_kind":"EXPECTED_EXCEPTION",'
    '"oracle_evidence_ids":["ev_..."],"oracle_derivation":"<verbatim text from evidence>"}',
)


def capability_block() -> str:
    """Compact, deterministic text for the generation prompt, rendered from the registry."""
    r = registry()
    lim = r["limits"]
    lines = [
        f"CAPABILITIES (registry {r['version']} digest {registry_digest()[:12]}; ONLY these can be executed):",
        "- relation kinds and required fields: " + "; ".join(f"{k}[{','.join(v)}]" if v else k for k, v in r["relation_requirements"].items()),
        "- post transforms: " + ",".join(r["post_transforms"]) + " | metamorphic transforms: " + ",".join(r["arg_transforms"]),
        "- bounded_oracle oracles: " + ",".join(r["bounded_oracles"]) + f" (<= {lim['bounded_oracle_values_max']} values)",
        "- raises exceptions: " + ",".join(e for e in r["exceptions"] if e != "AssertionError"),
        "- type_is names: " + ",".join(r["result_types"]),
        f"- inputs: JSON literals only ({', '.join(r['input_value_types'])}); <= {lim['max_inputs']} args; |int| <= 10^12; strings <= {lim['max_string']}; lists <= {lim['max_list']}; depth <= {lim['max_depth']}",
        "- precondition_checks kinds: " + ",".join(r["precondition_checks"]),
        "UNSUPPORTED (do NOT emit a test for a constraint that needs any of these; omit it): " + " | ".join(r["unsupported"]),
        "A test whose expectation is not literally stated in the cited evidence (oracle_derivation must be copied verbatim) will be quarantined.",
        "GENERIC VALID EXAMPLES (neutral names): " + " ".join(GENERIC_EXAMPLES),
    ]  # fmt: skip
    return "\n".join(lines)
