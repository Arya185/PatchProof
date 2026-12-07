"""Deterministic quotation-based evidence references. The model supplies an exact `quote`; TRUSTED host code resolves it against the ORIGINAL immutable evidence (digest verified),
requires exactly one exact (case-sensitive, no normalisation) occurrence, derives the Unicode half-open span and hands it to the unchanged grounding validator. No fuzzy matching;
no change to rules, expected values, trust classification or coverage."""

from __future__ import annotations

import json
from typing import Any

from patchproof.ecv_next3 import controller3, prompt3
from patchproof.product_next.runtime import EvidenceBoundController
from patchproof.verification.models import sha256_text

QUOTE_ADDENDUM = (
    "\nGROUNDING BY QUOTATION (replaces numeric offsets): in every grounding record give `quote` = an EXACT verbatim substring of the cited evidence text (it must occur exactly once in that evidence) "
    "and do NOT give span_start/span_end; the host derives the span itself. Keep `evidence_id`, `evidence_sha256`, `constraint_id`, `rule_id` as before."
)
BAD = {"span_start": -1, "span_end": -1}


def resolve_quotes(raw: str, evidence: dict[str, Any]) -> tuple[str, dict[str, str]]:
    """-> (transformed raw JSON, {test_id: failure_code}). Records without `quote` pass through untouched."""
    fails: dict[str, str] = {}
    try:
        obj = json.loads(raw[raw.index("{") :]) if "{" in raw else None
    except ValueError:
        return raw, fails
    if not isinstance(obj, dict) or not isinstance(obj.get("tests"), list):
        return raw, fails
    for t in obj["tests"]:
        if not isinstance(t, dict) or not isinstance(t.get("grounding"), list):
            continue
        for g in t["grounding"]:
            if not isinstance(g, dict) or "quote" not in g:
                continue
            q = g.pop("quote")
            code = None
            ev = evidence.get(g.get("evidence_id"))
            if "span_start" in g or "span_end" in g:
                code = "QUOTE_AND_SPAN_BOTH_GIVEN"
            elif ev is None:
                code = "QUOTE_EVIDENCE_NOT_FOUND"
            elif g.get("evidence_sha256") != sha256_text(ev.text):
                code = "EVIDENCE_DIGEST_MISMATCH"
            elif not isinstance(q, str) or not q.strip():
                code = "QUOTE_MISSING"
            else:
                n = ev.text.count(q)
                if n == 0:
                    code = "QUOTE_NOT_FOUND"
                elif n > 1:
                    code = "QUOTE_AMBIGUOUS"
                else:
                    s = ev.text.index(q)
                    g["span_start"], g["span_end"] = s, s + len(q)  # Unicode code points, half-open
            if code:
                g.update(BAD)  # forces rejection by the unchanged validator
                fails[str(t.get("test_id"))] = code
    return json.dumps(obj), fails


class _QuotePrompt:
    """Drop-in for the prompt3 module inside controller3.prepare(): same messages plus the quotation addendum."""

    @staticmethod
    def build_messages(*a: Any, **k: Any) -> list[dict[str, str]]:  # noqa: ANN401
        m = prompt3.build_messages(*a, **k)
        m[0] = {**m[0], "content": m[0]["content"] + QUOTE_ADDENDUM}
        return m

    prompt_hash = staticmethod(prompt3.prompt_hash)
    capability_text = staticmethod(prompt3.capability_text)


class QuoteController(EvidenceBoundController):
    def __init__(self, *a: Any, **k: Any) -> None:  # noqa: ANN401
        super().__init__(*a, **k)
        self.quote_failures: dict[str, str] = {}

    def _ingest(self, raw: str, round_no: int) -> Any:  # noqa: ANN401
        raw2, fails = resolve_quotes(raw, self.evidence)
        self.quote_failures.update(fails)
        n = len(self.diags)
        r = super()._ingest(raw2, round_no)
        for d in self.diags[n:]:
            if d.spec_id in fails and "INVALID_EVIDENCE_SPAN" in d.reason_codes:
                d.reason_codes = [fails[d.spec_id]]  # report the real cause, not the forced-span code
        return r

    def prepare(self) -> dict[str, Any]:
        saved = controller3.prompt3
        controller3.prompt3 = _QuotePrompt  # type: ignore[assignment]
        try:
            return super().prepare()
        finally:
            controller3.prompt3 = saved
