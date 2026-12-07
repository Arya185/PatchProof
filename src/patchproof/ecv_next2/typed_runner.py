"""Standalone TRUSTED runner (stdlib only, Python 3.9) executed inside the restricted sandbox. It receives an already validated,
compiled specification (concrete inputs, a restricted ACTUAL-side expression and a PRE-COMPUTED expected literal) and never evaluates
model text. Exit 0 = assertion held, 1 = assertion failed, 2 = execution error."""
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


def main():
    spec = json.load(open("/repro/spec.json"))
    sys.path.insert(0, "/workspace")
    try:
        fn = getattr(importlib.import_module(spec["module"]), spec["symbol"])
        value = actual_value(spec["actual"], fn(*spec["inputs"]))
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"passed": False, "error": type(exc).__name__}))
        return 2
    exp = spec["expected"]
    if spec["relation"] == "approx":
        ok = is_num(value) and is_num(exp) and math.isfinite(value) and abs(value - exp) <= max(spec.get("abs_tol", 0.0), spec.get("rel_tol", 1e-9) * max(abs(value), abs(exp)))
    else:
        ok = (is_num(value) == is_num(exp)) and (isinstance(value, bool) == isinstance(exp, bool)) and value == exp
    print(json.dumps({"passed": bool(ok), "actual": repr(value)[:80]}))
    return 0 if ok else 1


sys.exit(main())
