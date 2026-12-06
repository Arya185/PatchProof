"""TRUSTED ECV test runner. Reviewed code: it never evaluates model text.

Runs inside the network-less sandbox (Python 3.9), read-only mounted at /repro, with the repository tree
mounted read-only at /workspace (cwd, PYTHONPATH). It reads /repro/specs.json (validated by the host) and for
each spec: imports ONLY the validated module, calls ONLY the validated symbol with literal JSON arguments, and
checks one allowlisted relation. No eval/exec/subprocess/network/file access is reachable from spec data.
"""

import importlib
import json
import math
import random
import re
import signal
import sys

BANNED_MODULES = {
    "os",
    "sys",
    "subprocess",
    "socket",
    "shutil",
    "ctypes",
    "builtins",
    "importlib",
    "pathlib",
    "multiprocessing",
    "threading",
    "pickle",
    "marshal",
    "signal",
    "asyncio",
    "pty",
    "urllib",
    "http",
}
EXCEPTIONS = {
    "ValueError": ValueError,
    "TypeError": TypeError,
    "ZeroDivisionError": ZeroDivisionError,
    "KeyError": KeyError,
    "IndexError": IndexError,
    "AttributeError": AttributeError,
    "NotImplementedError": NotImplementedError,
    "OverflowError": OverflowError,
    "AssertionError": AssertionError,
}
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MOD_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")
MAX_TEXT = 300

POST = {
    "identity": lambda r: r,
    "len": len,
    "sorted_list": lambda r: sorted(list(r)),
    "sorted_set": lambda r: sorted(set(r)),
    "str": str,
    "repr": repr,
    "type_name": lambda r: type(r).__name__,
    "bool": bool,
}
ORACLES = {
    "identity": lambda x: x,
    "negate": lambda x: -x,
    "abs": abs,
    "square": lambda x: x * x,
    "double": lambda x: 2 * x,
    "is_even": lambda x: x % 2 == 0,
    "isqrt": lambda x: math.isqrt(x),
}
ARG_TRANSFORMS = {
    "swap_first_two": lambda a: [a[1], a[0]] + list(a[2:]) if len(a) >= 2 else a,
    "reverse_arg0": lambda a: [list(reversed(a[0]))] + list(a[1:]),
    "sort_arg0": lambda a: [sorted(a[0])] + list(a[1:]),
}
TYPES = {
    "int": int,
    "float": float,
    "str": str,
    "list": list,
    "tuple": tuple,
    "dict": dict,
    "set": set,
    "bool": bool,
    "NoneType": type(None),
}


OBSERVED = [None]


def category(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, (list, tuple, set, frozenset)):
        return "sequence"
    if isinstance(v, dict):
        return "mapping"
    if v is None:
        return "none"
    return "object"


class Timeout(Exception):
    pass


def _alarm(signum, frame):
    raise Timeout()


def decode(v):
    if isinstance(v, dict):
        if set(v) == {"$tuple"}:
            return tuple(decode(x) for x in v["$tuple"])
        return {k: decode(x) for k, x in v.items()}
    if isinstance(v, list):
        return [decode(x) for x in v]
    return v


def norm(v):
    if isinstance(v, (list, tuple)):
        return [norm(x) for x in v]
    if isinstance(v, (set, frozenset)):
        return sorted(norm(x) for x in v)
    return v


def short(v):
    s = repr(v)
    return s if len(s) <= MAX_TEXT else s[:MAX_TEXT] + "...<truncated>"


def evaluate(spec):
    """Return (status, message). status in pass|fail|error."""
    random.seed(spec["deterministic_seed"])
    module = spec["approved_module"]
    if not MOD_RE.match(module) or module.split(".")[0] in BANNED_MODULES:
        return "error", "module not permitted"
    if not NAME_RE.match(spec["approved_symbol"]):
        return "error", "symbol not permitted"
    try:
        mod = importlib.import_module(module)
    except Exception as exc:  # noqa: BLE001
        return "error", "import_error: %s: %s" % (type(exc).__name__, short(str(exc)))
    try:
        fn = getattr(mod, spec["approved_symbol"])
    except AttributeError:
        return "error", "symbol_missing: %s.%s" % (module, spec["approved_symbol"])
    args = decode(spec["bounded_inputs"])
    kwargs = decode(spec.get("kwargs") or {})
    member = spec.get("then_member")
    then_args = spec.get("then_args")
    if member is not None and not NAME_RE.match(member):
        return "error", "member not permitted"
    rel = spec["expected_relation"]
    kind = rel["kind"]
    post = POST[rel.get("post", "identity")]

    def call(*a, **k):
        r = fn(*a, **k)
        if member is not None:
            attr = getattr(r, member)
            r = attr(*decode(then_args)) if then_args is not None else attr
        return r

    if kind == "raises":
        want = EXCEPTIONS[rel["exception"]]
        try:
            r = call(*args, **kwargs)
        except want:
            return "pass", "raised %s as expected" % rel["exception"]
        except Exception as exc:  # noqa: BLE001
            return "fail", "raised %s, expected %s" % (type(exc).__name__, rel["exception"])
        return "fail", "no exception; returned %s" % short(r)
    try:
        if kind == "bounded_oracle":
            lo, hi, idx = rel["lo"], rel["hi"], rel["vary_arg"]
            for x in range(lo, hi + 1):
                a = list(args)
                a[idx] = x
                got = norm(post(call(*a, **kwargs)))
                want = norm(ORACLES[rel["oracle"]](x))
                if got != want:
                    return "fail", "x=%s: got %s, oracle %s" % (x, short(got), short(want))
            return "pass", "oracle held for %d inputs" % (hi - lo + 1)
        r = call(*args, **kwargs)
        if kind == "idempotent":
            r2 = fn(r)
            return (
                ("pass", "idempotent")
                if norm(post(r2)) == norm(post(r))
                else ("fail", "f(f(x))=%s != f(x)=%s" % (short(r2), short(r)))
            )
        if kind == "metamorphic":
            a2 = ARG_TRANSFORMS[rel["transform"]](list(args))
            r2 = call(*a2, **kwargs)
            return (
                ("pass", "invariant under %s" % rel["transform"])
                if norm(post(r)) == norm(post(r2))
                else (
                    "fail",
                    "%s vs %s under %s" % (short(post(r)), short(post(r2)), rel["transform"]),
                )
            )
        v = post(r)
        OBSERVED[0] = category(v)
        if kind == "equals":
            return (
                ("pass", "equal")
                if norm(v) == norm(rel["expected"])
                else ("fail", "got %s, expected %s" % (short(v), short(rel["expected"])))
            )
        if kind == "not_equals":
            return (
                ("pass", "differs")
                if norm(v) != norm(rel["expected"])
                else ("fail", "unexpectedly equal to %s" % short(v))
            )
        if kind == "contains":
            return (
                ("pass", "member present")
                if norm(rel["expected"]) in norm(list(v))
                else ("fail", "%s not in %s" % (short(rel["expected"]), short(v)))
            )
        if kind == "in_set":
            return (
                ("pass", "in set")
                if norm(v) in [norm(x) for x in rel["expected"]]
                else ("fail", "%s not in allowed set" % short(v))
            )
        if kind == "no_attribute":
            return (
                ("fail", "unexpected attribute %s present" % rel["name"])
                if hasattr(r, rel["name"])
                else ("pass", "attribute absent")
            )
        if kind == "has_attribute":
            return (
                ("pass", "attribute present")
                if hasattr(r, rel["name"])
                else ("fail", "attribute %s missing" % rel["name"])
            )
        if kind == "type_is":
            return (
                ("pass", "type ok")
                if type(r) is TYPES[rel["expected"]]
                else ("fail", "type %s, expected %s" % (type(r).__name__, rel["expected"]))
            )
        if kind == "length_equals":
            return (
                ("pass", "length ok")
                if len(r) == rel["expected"]
                else ("fail", "length %d, expected %s" % (len(r), rel["expected"]))
            )
        if kind == "is_sorted":
            lst = list(r)
            return (
                ("pass", "sorted")
                if lst == sorted(lst)
                else ("fail", "not sorted: %s" % short(lst))
            )
        if kind == "all_distinct":
            lst = norm(list(r))
            return (
                ("pass", "distinct")
                if len(lst) == len(set(map(repr, lst)))
                else ("fail", "duplicates in %s" % short(lst))
            )
        return "error", "unknown relation"
    except Timeout:
        raise
    except Exception as exc:  # noqa: BLE001
        return "error", "unexpected %s: %s" % (type(exc).__name__, short(str(exc)))


def main():
    try:
        with open("/repro/specs.json") as fh:
            specs = json.load(fh)["specs"]
    except Exception as exc:  # noqa: BLE001
        print("ECV_FATAL " + short(str(exc)))
        return 3
    signal.signal(signal.SIGALRM, _alarm)
    for spec in specs:
        OBSERVED[0] = None
        signal.alarm(int(spec.get("execution_timeout", 10)))
        try:
            status, msg = evaluate(spec)
        except Timeout:
            status, msg = "timeout", "exceeded %ss" % spec.get("execution_timeout", 10)
        except BaseException as exc:  # noqa: BLE001
            status, msg = "error", "runner: %s" % type(exc).__name__
        finally:
            signal.alarm(0)
        print(
            "ECV_RESULT "
            + json.dumps({"test_id": spec["test_id"], "status": status, "message": msg[:MAX_TEXT], "observed_category": OBSERVED[0]})
        )
        sys.stdout.flush()
    print("ECV_DONE %d" % len(specs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
