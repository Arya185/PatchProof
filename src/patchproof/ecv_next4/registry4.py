"""Declarative oracle-rule registry: the single source of the accepted grammar for the prompt, the correction feedback and the consistency tests.

The six legacy rules are NOT re-implemented here: their matchers stay in the frozen `ecv_next2.rules`; this registry only DESCRIBES them
(accepted forms, positive and negative generic examples) and the tests prove every description against the authoritative matcher. The new
`doc_example` rule is implemented in `docexample.py` and described here. Examples are newly constructed generic fixtures."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from patchproof.ecv_next2 import rules as legacy
from patchproof.ecv_next2 import typed
from patchproof.ecv_next2.grounding import MAX_SPAN

DOC_RULE = "doc_example"
# evidence trust categories each rule may cite (the validator enforces them; the registry documents them)
LEGACY_TRUST = ("documentation", "public_issue", "public_test")
DOC_TRUST_4 = ("documentation",)


@dataclass(frozen=True)
class RuleSpec:
    rule_id: str
    summary: str
    forms: tuple[str, ...]  # accepted textual forms with placeholders (never concrete expected values)
    positive: tuple[str, ...]  # generic spans the authoritative matcher MUST accept
    negative: tuple[str, ...]  # generic spans it MUST NOT accept as SUPPORTED
    evidence_trust: tuple[str, ...]
    required_preconditions: tuple[str, ...]
    actual_shape: str  # what the assertion actual side must be
    coverage: str  # regression-capable / defect-capable semantics (decided by the controller, restated here)


_COVER = ("Coverage class is decided by the trusted controller after baseline execution: a passing baseline gives regression-only coverage; "
          "a failing baseline gives defect coverage only for a required constraint backed by public-issue evidence. It is never decided by the specification.")

RULE_SPECS: tuple[RuleSpec, ...] = (
    RuleSpec("median_even", "median of an even-length sequence is the arithmetic mean of the two middle elements",
             ("<text mentioning 'median' and 'even'> ... 'arithmetic mean of the two middle elements|values|numbers|items'",),
             ("For an even-length sorted sequence, the median is the arithmetic mean of the two middle elements.",),
             ("The median of an even-length sequence is not the mean of the two middle values.", "For an even-length sequence the median is the upper middle element."),
             LEGACY_TRUST, ("nonempty", "all_numeric", "even_length", "sorted when the text says 'sorted'"), "result", _COVER),
    RuleSpec("median_odd", "median of an odd-length sequence is the middle element",
             ("<text mentioning 'median' and 'odd'> ... 'middle element|value|number|item' and no 'mean' or 'average'",),
             ("For an odd-length sequence, the median is the middle element.",),
             ("For an odd-length sequence, the median is the average of the middle values.",),
             LEGACY_TRUST, ("nonempty", "all_numeric", "odd_length", "sorted when the text says 'sorted'"), "result", _COVER),
    RuleSpec("mean_all", "result is the arithmetic mean or average of all elements",
             ("'arithmetic mean|average of [all] [the] elements|values|numbers|items'",),
             ("The score is the average of all the values.",),
             ("The score is the average of the top values.",),
             LEGACY_TRUST, ("nonempty", "all_numeric"), "result", _COVER),
    RuleSpec("explicit_example", "explicit prose input-output example",
             ("[For example, |e.g., ]<symbol>(<JSON literal arguments>) returns|is|==|equals|gives <literal>.   (the whole span, nothing else)",),
             ('slugify("Hello World") returns "hello-world".',),
             ("slugify(x) returns hello-world.", 'For example, slugify("Hello World") does not return "hello world".'),
             LEGACY_TRUST, (), "result", _COVER),
    RuleSpec("member_value", "explicit member-value relationship of a result",
             ("<symbol>(<single literal>).<member> is|==|equals <literal>.   (member must be one of: " + ", ".join(sorted(typed.MEMBER_REGISTRY)) + ")",),
             ("make_point(1).name is 'origin'.",),
             ("make_point(1).name is not 'origin'.",),
             LEGACY_TRUST, (), "member", _COVER),
    RuleSpec("length_equals", "explicit length relationship of a result",
             ("len(<symbol>(<JSON literal arguments>)) ==|equals|is <non-negative integer>.   (the whole span)",),
             ('len(tokenize("a b c")) == 3.',),
             ("len(tokenize(text)) == three.",),
             LEGACY_TRUST, (), "len", _COVER),
    RuleSpec(DOC_RULE, "documentation example: one doctest call with literal arguments and one line of literal output (Phase 9.1)",
             (">>> <symbol>(<literal>, ...)   followed by exactly ONE output line; the span is exactly these two lines (no prose, no 'doctest:' directive, no '...').",
              "literal arguments: int, float, str, bool, None, or a list of those (at most 8 items, nesting depth 2); positional only; the callable must be a plain public name.",
              "literal output: int, float, str, bool or a list of those, written exactly as the example prints it; multi-line, ellipsis, tracebacks, memory addresses and object representations are unsupported."),
             (">>> clamp(15, 0, 10)\n10",),
             (">>> clamp(15, 0, 10)", ">>> x = clamp(15, 0, 10)\n10", ">>> clamp(15, 0, 10)\nClamped(10)", ">>> clamp(lo=0, hi=10, value=15)\n10", ">>> clamp(15, 0, 10)\n10\n11"),
             DOC_TRUST_4, (), "result", _COVER + " Documentation examples never cover a defect on their own: a baseline failure is quarantined as an unconfirmed divergence."),
)
BY_ID = {r.rule_id: r for r in RULE_SPECS}

GENERIC_PROSE_EVIDENCE = 'slugify("Hello World") returns "hello-world".'
GENERIC_DOC_EVIDENCE = ">>> clamp(15, 0, 10)\n10"


def rule_ids() -> list[str]:
    return [r.rule_id for r in RULE_SPECS]


def consistency_errors() -> list[str]:
    """Every description is proven against the authoritative matcher; any drift is reported (tests require an empty list)."""
    errs: list[str] = []
    if set(rule_ids()) != set(legacy.RULES) | {DOC_RULE}:
        errs.append(f"rule id mismatch: registry={sorted(rule_ids())} legacy+doc={sorted(set(legacy.RULES) | {DOC_RULE})}")
    for r in RULE_SPECS:
        if r.rule_id == DOC_RULE:
            continue
        rule = legacy.RULES[r.rule_id]
        for t in r.positive:
            if rule.match(" ".join(t.split()), {}).status != legacy.SUPPORTED:
                errs.append(f"{r.rule_id}: positive example not SUPPORTED by the authoritative matcher: {t!r}")
        for t in r.negative:
            if rule.match(" ".join(t.split()), {}).status == legacy.SUPPORTED:
                errs.append(f"{r.rule_id}: negative example is SUPPORTED: {t!r}")
    return errs


def expression_grammar_text() -> str:
    return ("Expression nodes ({\"op\": ...}); nothing else is accepted: literals int,float,bool,str,null; list,tuple (items); arg(index); result (assertion actual side ONLY); add,sub,mul,div (left,right); len(arg); index(seq,idx); "
            + ",".join(typed.AGG) + "(arg); " + ",".join(typed.CMP) + " (left,right); and,or,not (args); predicates " + ",".join(typed.PRED) + " (arg); member(obj=result,name in " + ",".join(sorted(typed.MEMBER_REGISTRY))
            + "); approx(left,right,rel_tol,abs_tol). Limits: depth<=" + str(typed.MAX_DEPTH) + ", nodes<=" + str(typed.MAX_NODES) + ", collection<=" + str(typed.MAX_COLLECTION) + ", string<=" + str(typed.MAX_STRING) + ".")


def rule_forms_text() -> list[str]:
    out = []
    for r in RULE_SPECS:
        out.append(f"- {r.rule_id}: {r.summary}. Accepted evidence trust: {', '.join(r.evidence_trust)}. Actual side: {r.actual_shape}. Required preconditions: {', '.join(r.required_preconditions) or 'none'}.")
        out += [f"    form: {f}" for f in r.forms]
    return out


def registry_digest() -> str:
    body = json.dumps([[r.rule_id, r.summary, r.forms, r.positive, r.negative, r.evidence_trust, r.required_preconditions, r.actual_shape] for r in RULE_SPECS], sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()


SPAN_LIMIT = MAX_SPAN
