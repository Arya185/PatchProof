"""Behavioral derivation rule registry. Each rule recognises a NARROW textual form in a validated evidence span, supplies the
required executable preconditions and constructs the expected-value expression from trusted semantics (never from the model).
Anything not recognised is UNSUPPORTED; negated, contradictory or ambiguous text is UNCERTAIN; both are quarantined."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from patchproof.ecv_next2.typed import is_num

SUPPORTED, UNSUPPORTED, UNCERTAIN = "SUPPORTED", "UNSUPPORTED", "UNCERTAIN"
NEG = re.compile(r"\b(not|never|no longer|cannot|can't|isn't|aren't|doesn't|don't|except|unless|incorrect(?:ly)?|wrong(?:ly)?|instead of|rather than|bug|should not)\b|n't\b")
ALT = re.compile(r"\b(upper|lower|larger|smaller|higher|greater|first|second|left|right|either)\b")


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip().lower()


def lit_node(v: Any) -> dict[str, Any]:
    if isinstance(v, bool):
        return {"op": "bool", "value": v}
    if isinstance(v, int):
        return {"op": "int", "value": v}
    if isinstance(v, float):
        return {"op": "float", "value": v}
    if isinstance(v, str):
        return {"op": "str", "value": v}
    if v is None:
        return {"op": "null"}
    if isinstance(v, (list, tuple)):
        return {"op": "list", "items": [lit_node(x) for x in v]}
    raise ValueError("unsupported literal")


def parse_lit(s: str) -> Any:
    s = s.strip().rstrip(".")
    if re.fullmatch(r"'[A-Za-z0-9_ .\-]*'", s):
        return s[1:-1]
    return json.loads(s)


@dataclass(frozen=True)
class Match:
    status: str
    detail: str = ""
    parsed: dict[str, Any] | None = None


@dataclass(frozen=True)
class Rule:
    rule_id: str
    match: Callable[[str, dict[str, Any]], Match]
    required_preconditions: Callable[[dict[str, Any]], list[dict[str, Any]]]
    expected: Callable[[dict[str, Any], list[Any], str], dict[str, Any]]  # parsed, concrete inputs, symbol -> expression tree dict


def _arg(i: int = 0) -> dict[str, Any]:
    return {"op": "arg", "index": i}


def _pre(op: str) -> dict[str, Any]:
    return {"op": op, "arg": _arg()}


def _guard(text: str) -> Match | None:
    text = text.lower()
    if NEG.search(text) or ALT.search(text):
        return Match(UNCERTAIN, "negated, contradictory or alternative-definition wording")
    return None


def _median(parity: str) -> Callable[[str, dict[str, Any]], Match]:
    def m(t: str, params: dict[str, Any]) -> Match:
        t = t.lower()
        if "median" not in t or parity not in t:
            return Match(UNSUPPORTED, "no median-of-this-parity statement")
        g = _guard(t)
        if g:
            return g
        if parity == "even":
            ok = re.search(r"arithmetic mean of the two middle (elements|values|numbers|items)", t)
        else:
            ok = re.search(r"\bmiddle (element|value|number|item)\b", t) and not re.search(r"\bmean\b|\baverage\b", t)
        if not ok:
            return Match(UNSUPPORTED, "the definition is not one of the recognised forms")
        return Match(SUPPORTED, "", {"sorted_required": "sorted" in t})
    return m


def _median_pre(parity: str) -> Callable[[dict[str, Any]], list[dict[str, Any]]]:
    def p(parsed: dict[str, Any]) -> list[dict[str, Any]]:
        out = [_pre("nonempty"), _pre("all_numeric"), _pre("even_length" if parity == "even" else "odd_length")]
        return out + ([_pre("sorted")] if parsed.get("sorted_required") else [])
    return p


def _median_expected(parity: str) -> Callable[[dict[str, Any], list[Any], str], dict[str, Any]]:
    def e(parsed: dict[str, Any], inputs: list[Any], symbol: str) -> dict[str, Any]:
        xs = inputs[0]
        if not isinstance(xs, list) or not xs or not all(is_num(x) for x in xs):
            raise ValueError("RULE_PRECONDITION_VIOLATED")
        s = sorted(xs)
        n = len(s)
        if parity == "even":
            if n % 2:
                raise ValueError("RULE_PRECONDITION_VIOLATED")
            return {"op": "div", "left": {"op": "add", "left": {"op": "index", "seq": lit_node(s), "idx": {"op": "int", "value": n // 2 - 1}}, "right": {"op": "index", "seq": lit_node(s), "idx": {"op": "int", "value": n // 2}}}, "right": {"op": "int", "value": 2}}
        if n % 2 == 0:
            raise ValueError("RULE_PRECONDITION_VIOLATED")
        return {"op": "index", "seq": lit_node(s), "idx": {"op": "int", "value": n // 2}}
    return e


def _mean_match(t: str, params: dict[str, Any]) -> Match:
    t = t.lower()
    if not re.search(r"(arithmetic mean|average) of (all )?(the )?(elements|values|numbers|items)", t):
        return Match(UNSUPPORTED, "no mean-of-all-elements statement")
    return _guard(t) or Match(SUPPORTED, "", {})


def _mean_expected(parsed: dict[str, Any], inputs: list[Any], symbol: str) -> dict[str, Any]:
    xs = inputs[0]
    if not isinstance(xs, list) or not xs or not all(is_num(x) for x in xs):
        raise ValueError("RULE_PRECONDITION_VIOLATED")
    return {"op": "mean", "arg": lit_node(xs)}


_CALL = r"(?P<sym>[A-Za-z_][A-Za-z0-9_]*)\((?P<args>[^()]*)\)"


def _example_match(t: str, params: dict[str, Any]) -> Match:
    m = re.fullmatch(rf"(?:for example,? |e\.g\.,? )?{_CALL} (?:returns|is|==|equals|gives) (?P<val>.+?)\.?", t, re.IGNORECASE)
    if not m:
        return Match(UNSUPPORTED, "not an explicit input-output example")
    g = _guard(t)
    if g:
        return g
    try:
        args = json.loads("[" + m["args"] + "]")
        return Match(SUPPORTED, "", {"symbol": m["sym"], "args": args, "value": parse_lit(m["val"])})
    except (ValueError, json.JSONDecodeError):
        return Match(UNSUPPORTED, "example literals are not JSON")


def _example_expected(parsed: dict[str, Any], inputs: list[Any], symbol: str) -> dict[str, Any]:
    if parsed["symbol"] != symbol or parsed["args"] != inputs:
        raise ValueError("DERIVATION_RULE_MISMATCH")  # the example is about a different call
    return lit_node(parsed["value"])


def _member_match(t: str, params: dict[str, Any]) -> Match:
    m = re.fullmatch(rf"{_CALL}\.(?P<mem>[A-Za-z_][A-Za-z0-9_]*) (?:is|==|equals) (?P<val>.+?)\.?", t, re.IGNORECASE)
    if not m:
        return Match(UNSUPPORTED, "not an explicit member-value relationship")
    g = _guard(t)
    if g:
        return g
    try:
        args = [parse_lit(m["args"])] if m["args"].strip() else []
        return Match(SUPPORTED, "", {"symbol": m["sym"], "args": args, "member": m["mem"], "value": parse_lit(m["val"])})
    except (ValueError, json.JSONDecodeError):
        return Match(UNSUPPORTED, "member example literals are not simple literals")


def _member_expected(parsed: dict[str, Any], inputs: list[Any], symbol: str) -> dict[str, Any]:
    if parsed["symbol"] != symbol or parsed["args"] != inputs:
        raise ValueError("DERIVATION_RULE_MISMATCH")
    return lit_node(parsed["value"])


def _len_match(t: str, params: dict[str, Any]) -> Match:
    m = re.fullmatch(rf"len\({_CALL}\) (?:==|equals|is) (?P<n>\d+)\.?", t, re.IGNORECASE)
    if not m:
        return Match(UNSUPPORTED, "not an explicit collection-length relationship")
    g = _guard(t)
    if g:
        return g
    try:
        return Match(SUPPORTED, "", {"symbol": m["sym"], "args": json.loads("[" + m["args"] + "]"), "n": int(m["n"])})
    except (ValueError, json.JSONDecodeError):
        return Match(UNSUPPORTED, "length example literals are not JSON")


def _len_expected(parsed: dict[str, Any], inputs: list[Any], symbol: str) -> dict[str, Any]:
    if parsed["symbol"] != symbol or parsed["args"] != inputs:
        raise ValueError("DERIVATION_RULE_MISMATCH")
    return {"op": "int", "value": parsed["n"]}


RULES: dict[str, Rule] = {
    "median_even": Rule("median_even", _median("even"), _median_pre("even"), _median_expected("even")),
    "median_odd": Rule("median_odd", _median("odd"), _median_pre("odd"), _median_expected("odd")),
    "mean_all": Rule("mean_all", _mean_match, lambda p: [_pre("nonempty"), _pre("all_numeric")], _mean_expected),
    "explicit_example": Rule("explicit_example", _example_match, lambda p: [], _example_expected),
    "member_value": Rule("member_value", _member_match, lambda p: [], _member_expected),
    "length_equals": Rule("length_equals", _len_match, lambda p: [], _len_expected),
}
# what each rule needs the ASSERTION actual-side to look like (compatibility check against the rule)
ACTUAL_SHAPE = {"median_even": "result", "median_odd": "result", "mean_all": "result", "explicit_example": "result", "member_value": "member", "length_equals": "len"}
