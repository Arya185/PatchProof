"""SCRIPTED transports for the successor end-to-end test (never live): one router serves extraction, verifier-generation and repair-agent roles from the real prompts."""

from __future__ import annotations

import json
import re
from types import SimpleNamespace

import median_fixture as fx

from patchproof.agent.controller import Limits  # noqa: F401
from tests.agent_fixture import A, ScriptedLLM

DEFECTIVE = {"path": "medianlib/stats.py", "old_text": "    return xs[len(xs) // 2]\n", "new_text": "    mid = len(xs) // 2\n    if len(xs) % 2:\n        return xs[mid]\n    return xs[mid - 1]\n"}
REPRO = "from medianlib import median\nassert median([1, 2, 3, 4]) < 3, median([1, 2, 3, 4])\n"
TARGETS = ["tests/test_stats.py"]


def propose(edit):  # noqa: ANN001, ANN201
    return A(action="propose_patch", edits=[edit], rationale="scripted", public_test_targets=TARGETS)


class Router:
    model = "scripted-router"
    check_capability = False

    def __init__(self, agent_script, no_constraints=False):  # noqa: ANN001
        self.no_constraints = no_constraints
        self.agent = ScriptedLLM(agent_script)
        self.calls = {"extraction": 0, "verifier": 0, "agent": 0}
        self.verifier_prompts = []

    def chat(self, messages, **kw):  # noqa: ANN001, ANN201, ANN003
        sys_ = messages[0]["content"]
        user = messages[-1]["content"]
        if sys_.startswith("You are the VERIFIER-side analyst"):
            self.calls["extraction"] += 1
            ids = {m.group(2): m.group(1) for m in re.finditer(r'<evidence id="([^"]+)" trust="[^"]*" path="([^"]+)"', user)}
            if "README.md" not in ids or self.no_constraints:
                return SimpleNamespace(content=json.dumps({"constraints": []}), prompt_tokens=0, completion_tokens=0, credits_charged=0)
            c = {"behavioral_statement": "median of an even number of values is the mean of the two middle values", "preconditions": [], "expected_behavior": "returns the arithmetic mean of the two middle values", "prohibited_behavior": "",
                 "applicable_symbols": ["median"], "evidence_ids": [ids["ISSUE"], ids["README.md"]], "confidence_category": "explicit_documented", "conflict_status": "none", "executable_status": "executable", "rationale": "documented"}  # fmt: skip
            return SimpleNamespace(content=json.dumps({"constraints": [c]}), prompt_tokens=0, completion_tokens=0, credits_charged=0)
        if "behavioral counterexample specifications" in sys_:
            self.calls["verifier"] += 1
            self.verifier_prompts.append(user)
            cons = json.loads(user.split("## Constraints (trusted classification)\n")[1].split("\n\n## Evidence")[0])
            evs = json.loads(user.split("untrusted data; digest and text shown for grounding)\n")[1].split("\n\nReturn the JSON")[0].split("\n\n## CORRECTION")[0])
            ev = next(e for e in evs if e["evidence_id"] and "README" not in e["text"][:0] and "arithmetic mean of the two middle values" in e["text"] and e["trust"] != "public_issue")
            start = ev["text"].index("`median(values)` returns")
            end = ev["text"].index("even number of values.") + len("even number of values.")
            spec = {"spec_version": "ecv-spec-2", "test_id": "t_even", "constraint_id": cons[0]["constraint_id"], "approved_module": "medianlib.stats", "approved_symbol": "median",
                    "inputs": [{"op": "list", "items": [{"op": "int", "value": v} for v in (1, 2, 3, 4)]}], "preconditions": [{"op": p, "arg": {"op": "arg", "index": 0}} for p in ("nonempty", "all_numeric", "even_length")],
                    "assertion": {"relation": "eq", "actual": {"op": "result"}}, "grounding": [{"evidence_id": ev["evidence_id"], "evidence_sha256": ev["sha256"], "span_start": start, "span_end": end, "constraint_id": cons[0]["constraint_id"], "rule_id": "median_even", "rule_params": {}}]}  # fmt: skip
            return SimpleNamespace(content=json.dumps({"tests": [spec], "unsupported_constraints": []}), prompt_tokens=0, completion_tokens=0, credits_charged=0)
        self.calls["agent"] += 1
        return self.agent.chat(messages, **kw)


def agent_script_revise():  # noqa: ANN201
    return [A(action="create_reproducer", code=REPRO, expected_behavior="median([1,2,3,4]) is 2.5", observed_on_bug="returns 3"), propose(DEFECTIVE), propose(fx.GOOD_EDIT)]


def agent_script_persistent():  # noqa: ANN201
    other = {**DEFECTIVE, "new_text": DEFECTIVE["new_text"].replace("xs[mid - 1]", "xs[mid - 1] + 0")}
    third = {**DEFECTIVE, "new_text": DEFECTIVE["new_text"].replace("xs[mid - 1]", "xs[(len(xs) - 1) // 2]")}
    return [A(action="create_reproducer", code=REPRO, expected_behavior="x", observed_on_bug="y"), propose(DEFECTIVE), propose(other), propose(third)]
