"""Registry-derived successor guidance (ecv-next-prompt-0.1). Wraps the frozen `build_spec_messages`; never advertises a capability the
runner cannot execute (all lists come from `capabilities.registry()`)."""

from __future__ import annotations

import json
from typing import Any

from patchproof.ecv_next.diagnostics import SPEC_SCHEMA
from patchproof.verification.capabilities import registry, registry_digest
from patchproof.verification.counterexamples import build_spec_messages

PROMPT_VERSION = "ecv-next-prompt-0.1"


def successor_guidance() -> str:
    r = registry()
    return "\n".join([
        f"## ECV SUCCESSOR RULES (prompt {PROMPT_VERSION}, spec schema {SPEC_SCHEMA}, capability registry {registry_digest()[:12]}); these are validator-enforced",
        "REQUIRED vs ADVISORY: a constraint is REQUIRED when it is definitive (explicit documentation or a public test) and executable; its tests decide the outcome. Other constraints are ADVISORY: their tests never substitute for a required constraint.",
        "PRECONDITIONS ARE MANDATORY: if a constraint lists any `preconditions`, `precondition_checks` is REQUIRED on every test for it (it is not optional). Supported kinds: " + ", ".join(r["precondition_checks"]) + ". Each check must correspond to the stated precondition; a non-empty but unrelated check does not satisfy it and the test is quarantined.",
        "If a precondition cannot be expressed with those kinds, the constraint is UNSUPPORTED: omit its tests and list it under top-level `unsupported_constraints`: [{\"constraint_id\": \"con_...\", \"reason\": \"short text\"}].",
        "SUPPORTED relation kinds: " + ", ".join(r["relation_kinds"]) + ". Exceptions allowed: " + ", ".join(e for e in r["exceptions"] if e != "AssertionError") + ". Inputs: " + ", ".join(r["input_value_types"]) + ".",
        "UNSUPPORTED (never emit): " + " | ".join(r["unsupported"]),
        "GROUNDING: `oracle_evidence_ids` must be ids of evidence cited by the constraint; `oracle_derivation` must be copied VERBATIM from that evidence (case-insensitive, whitespace collapsed); for DOCUMENTED_LITERAL the expected literal must appear inside the quote and the evidence must be documentation; for PUBLIC_TEST_EXPECTATION it must be a public test. Do not paraphrase, do not write your own examples as quotations, do not derive from the current implementation.",
        "Reply: one JSON object {\"tests\": [...], \"unsupported_constraints\": [...]}.",
    ])


def build_successor_messages(constraints: list[Any], hints: list[dict[str, str]], feedback: dict[str, Any] | None = None) -> list[dict[str, str]]:
    msgs = build_spec_messages(constraints, hints, fix=None, v11=True)
    msgs[0] = {"role": "system", "content": msgs[0]["content"] + "\n" + successor_guidance()}
    if feedback:
        msgs[1] = {"role": "user", "content": msgs[1]["content"] + "\n\n## CORRECTION FEEDBACK (structured reason codes only)\n" + json.dumps(feedback, indent=1)[:6000]}
    return msgs
