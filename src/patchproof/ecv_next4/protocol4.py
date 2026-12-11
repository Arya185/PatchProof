"""Development protocol `ecv-next-expressibility-0.4` (DEVELOPMENT-ONLY; parent ecv-next-controller-0.3 and its parents). Pins the new package, the
frozen parent files it reuses unchanged, the rule registry, the prompt, the documentation-example parser limits and the declared capabilities."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from patchproof.ecv_next4 import VERSION_3, VERSION_4, docexample, prompt4, registry4
from patchproof.product.config import PROJECT_ROOT

PROTOCOL = VERSION_4
PKG = Path(__file__).parent
PATH = PKG / "protocol_manifest_0_4.json"
SOURCES = ("__init__.py", "registry4.py", "prompt4.py", "feedback4.py", "docexample.py", "grounding4.py", "analyze4.py", "execute4.py", "typed_runner4.py", "controller4.py", "census.py")
FROZEN_PARENT_FILES = tuple(f"src/patchproof/{p}" for p in (
    "ecv_next/feedback.py", "ecv_next/coverage.py", "ecv_next/diagnostics.py", "ecv_next2/rules.py", "ecv_next2/typed.py", "ecv_next2/typed_runner.py", "ecv_next2/grounding.py", "ecv_next2/spec2.py",
    "ecv_next2/analyze2.py", "ecv_next2/execute.py", "ecv_next3/prompt3.py", "ecv_next3/decision3.py", "ecv_next3/controller3.py", "ecv_next3/fixtures.py"))  # fmt: skip
PARENT_MANIFESTS = {"ecv-next-diagnostics-0.1": "src/patchproof/ecv_next/protocol_manifest_0_1.sha256", "ecv-next-grounding-0.2": "src/patchproof/ecv_next2/protocol_manifest_0_2.sha256",
                    VERSION_3: "src/patchproof/ecv_next3/protocol_manifest_0_3.sha256"}  # fmt: skip


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _rel_sha(rel: str) -> str | None:
    p = PROJECT_ROOT / rel
    return _sha(p.read_bytes()) if p.exists() else None


def build() -> dict[str, object]:
    return {"protocol": PROTOCOL, "parent_version": VERSION_3,
            "classification": "DEVELOPMENT-ONLY; explicitly selectable (no default); NOT used in the Phase 8 prospective campaign",
            "design_provenance": "Design informed by the Phase 8 diagnostic failures (20 of 21 spec rejections at the rule stage); any rerun on the already graded cases is exploratory, not prospective.",
            "parents": {k: (PROJECT_ROOT / v).read_text().strip() if (PROJECT_ROOT / v).exists() else None for k, v in PARENT_MANIFESTS.items()},
            "frozen_parent_file_sha256": {r: _rel_sha(r) for r in FROZEN_PARENT_FILES},
            "source_sha256": {n: _sha((PKG / n).read_bytes()) for n in SOURCES},
            "rule_registry": {"rule_ids": registry4.rule_ids(), "digest": registry4.registry_digest(), "consistency_errors": registry4.consistency_errors()},
            "prompt_version": prompt4.PROMPT_VERSION, "prompt_hash": prompt4.prompt_hash(),
            "doc_example_parser": {"version": docexample.PARSER_VERSION, "max_source_chars": docexample.MAX_SOURCE_CHARS, "max_output_chars": docexample.MAX_OUTPUT_CHARS, "max_args": docexample.MAX_ARGS,
                                   "max_list_items": docexample.MAX_LIST_ITEMS, "max_depth": docexample.MAX_DEPTH, "max_str": docexample.MAX_STR, "max_int": docexample.MAX_INT, "denylist": sorted(docexample.DENY)},
            "capabilities": ["grammar-aware prompt generated from the rule registry", "structured correction feedback covering rule-stage codes (diagnostic only)",
                             "doc_example rule: one literal doctest call + one literal output line from documentation evidence, strict type-exact value comparison in the restricted sandbox",
                             "documentation-example baseline classification: regression coverage only; a baseline divergence is quarantined, never a defect oracle"],
            "unchanged_protections": ["no generation after freeze", "candidate never shown to generator", "frozen suite hash and runner hash checked before candidate evaluation", "NOT_RUN separate from ABSTAIN",
                                      "missing mutation evidence prevents ACCEPT", "legacy rules validated by the frozen validate_spec2", "at most one correction round, two generation requests", "no extra model calls in feedback"],
            "budgets": {"max_generation_requests": 2, "correction_rounds": 1, "mutation_attempts": 4, "exec_timeout_s": 60},
            "test_configuration": {"tests": ["tests/unit/test_ecv_next4.py", "tests/unit/test_ecv_next4_doc.py", "tests/unit/test_ecv_next4_census.py"], "fixtures": "newly constructed benign scripted fixtures; real restricted Docker; never live", "inference": "none"}}  # fmt: skip


def write() -> str:
    body = json.dumps(build(), indent=1, sort_keys=True)
    PATH.write_text(body)
    PATH.with_suffix(".sha256").write_text(_sha(body.encode()) + "\n")
    return _sha(body.encode())


def verify() -> dict[str, object]:
    if not PATH.exists():
        return {"ok": False}
    body = PATH.read_text()
    return {"ok": json.loads(body) == build() and _sha(body.encode()) == PATH.with_suffix(".sha256").read_text().strip(), "digest": _sha(body.encode())}
