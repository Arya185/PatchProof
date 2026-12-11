"""Standalone TRUSTED runner for ecv-next-expressibility-0.4 (stdlib only, Python 3.9, executed inside the restricted sandbox).

Superset of the frozen typed_runner: identical payload fields and exit codes (0 = assertion held, 1 = failed, 2 = execution error), plus
`compare: "strict_literal"` used by `doc_example`: VALUE equality of supported literals with exact recursive types (bool is not int, int is not
float, list is not tuple). It never evaluates model or documentation text and never uses repr for the comparison."""
import importlib
import json
import math
import sys

MEMBERS = {"name"}


def actual_value(node, result):
    op = node["op"]
    if op == "result":
        return result
    if op == "member":
        if node["name"] not in MEMBERS or node["obj"]["op"] != "result":
            raise ValueError("member not allowed")
        return getattr(result, node["name"])
    if op == "len":
        return len(actual_value(node["arg"], result))
    if op == "index":
        return actual_value(node["seq"], result)[node["idx"]["value"]]
    raise ValueError("unsupported actual expression")


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def strict_equal(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(strict_equal(x, y) for x, y in zip(a, b))  # noqa: B905  (lengths checked; zip strict= needs py3.10)
    if isinstance(a, float):
        return math.isfinite(a) and math.isfinite(b) and a == b
    return bool(a == b)


def main():
    spec = json.load(open("/repro/spec.json"))
    sys.path.insert(0, "/workspace")
    try:
        fn = getattr(importlib.import_module(spec["module"]), spec["symbol"])
        value = actual_value(spec["actual"], fn(*spec["inputs"]))
    except BaseException as exc:  # noqa: BLE001
        print(json.dumps({"passed": False, "error": type(exc).__name__}))
        return 2
    exp = spec["expected"]
    if spec.get("compare") == "strict_literal":
        ok = strict_equal(value, exp)
    elif spec["relation"] == "approx":
        ok = is_num(value) and is_num(exp) and math.isfinite(value) and abs(value - exp) <= max(spec.get("abs_tol", 0.0), spec.get("rel_tol", 1e-9) * max(abs(value), abs(exp)))
    else:
        ok = (is_num(value) == is_num(exp)) and (isinstance(value, bool) == isinstance(exp, bool)) and value == exp
    print(json.dumps({"passed": bool(ok), "value_type": type(value).__name__}))
    return 0 if ok else 1


sys.exit(main())
