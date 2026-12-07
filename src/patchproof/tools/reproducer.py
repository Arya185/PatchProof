"""Reproducer source validation and outcome classification.

A reproducer is a small Python script that must fail with an uncaught AssertionError when the
reported bug is present and exit 0 when it is absent. It runs ONLY inside the network-less Docker
sandbox, read-only mounted at /repro, with the source tree mounted read-only at /workspace.
"""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass

MAX_REPRO_CHARS = 20_000
BANNED_IMPORTS = frozenset(
    {"subprocess", "socket", "ctypes", "shutil", "urllib", "http", "requests", "multiprocessing",
     "os", "pathlib", "importlib", "pty", "signal", "threading", "asyncio", "pickle", "marshal", "builtins"}
)  # fmt: skip
BANNED_CALLS = frozenset({"eval", "exec", "compile", "__import__", "open", "input", "breakpoint"})


def repro_sha256(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def validate_reproducer(code: str) -> None:
    """Raise ValueError if the reproducer is unsafe or malformed (static AST check, no execution)."""
    if not isinstance(code, str) or not code.strip():
        raise ValueError("empty reproducer")
    if len(code) > MAX_REPRO_CHARS:
        raise ValueError("reproducer too large")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(f"reproducer is not valid Python: {exc.msg}") from None
    has_assert = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] in BANNED_IMPORTS:
                    raise ValueError(f"import of {a.name!r} is not allowed in reproducers")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] in BANNED_IMPORTS:
                raise ValueError(f"import from {node.module!r} is not allowed in reproducers")
        elif isinstance(node, ast.Call):
            f = node.func
            name = (
                f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            )
            if name in BANNED_CALLS:
                raise ValueError(f"call to {name!r} is not allowed in reproducers")
        elif isinstance(node, ast.Assert):
            has_assert = True
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr in {
            "__subclasses__", "__globals__", "__builtins__", "__code__", "__class__.__base__"
        }:  # fmt: skip
            raise ValueError(f"attribute {node.attr!r} is not allowed in reproducers")
    if not has_assert:
        raise ValueError(
            "a reproducer must contain at least one assert stating the expected behaviour"
        )


@dataclass(frozen=True)
class ReproOutcome:
    status: str  # behavioral_failure | passes | import_error | malformed | timeout | other_error
    exit_code: int | None
    detail: str


def classify(exit_code: int | None, stdout: str, stderr: str, timed_out: bool) -> ReproOutcome:
    """Distinguish a genuine behavioural failure from import errors, timeouts and malformed code.

    A nonzero exit alone is never treated as reproduction."""
    if timed_out:
        return ReproOutcome("timeout", None, "execution timed out")
    if exit_code == 0:
        return ReproOutcome("passes", 0, "assertions held (bug not observed)")
    err = stderr or ""
    if "SyntaxError" in err or "IndentationError" in err:
        return ReproOutcome("malformed", exit_code, "syntax error in reproducer or imported code")
    if "ModuleNotFoundError" in err or "ImportError" in err:
        return ReproOutcome(
            "import_error", exit_code, "import failed before behaviour was exercised"
        )
    traceback_in_repro = 'File "/repro/repro.py"' in err
    if "AssertionError" in err and traceback_in_repro and exit_code == 1:
        return ReproOutcome("behavioral_failure", exit_code, "assertion in reproducer failed")
    return _classify_exception(exit_code, err)


# Exception types that indicate a wrong setup / API usage rather than the reported defect.
SETUP_EXCEPTIONS = frozenset({"NameError", "UnboundLocalError", "AttributeError", "TypeError", "SyntaxError", "IndentationError", "KeyboardInterrupt"})  # fmt: skip
_FRAME = re.compile(r'File "([^"]+)", line (\d+), in [^\n]*\n    ([^\n]*)')


def _classify_exception(exit_code: int | None, err: str) -> ReproOutcome:
    """Diagnostic reason codes only; NO exception ever confirms a reproduction.

    Whether an exception raised inside the repository is the reported defect or the library's documented
    rejection of invalid input cannot be decided from the traceback alone (it needs the public behavioural
    contract, the claimed-versus-executed input and the input preconditions). Without a trusted check of
    those, the outcome is conservatively `other_error` (an unconfirmed reproduction). Codes (stable):
    SETUP_ERROR:<T>, EXCEPTION_IN_REPOSITORY_UNCONFIRMED:<T>, EXCEPTION_OUTSIDE_ASSERTION, NO_ASSERTION_FAILURE.
    Only an uncaught AssertionError raised by the reproducer's own assert confirms a reproduction."""
    lines = [ln for ln in err.strip().splitlines() if ln.strip()]
    last = lines[-1] if lines else ""
    etype = last.split(":", 1)[0].strip().split(".")[-1]
    frames = _FRAME.findall(err)
    if etype in SETUP_EXCEPTIONS:
        return ReproOutcome("other_error", exit_code, f"SETUP_ERROR:{etype}")
    repro_assert = any(
        f[0] == "/repro/repro.py" and f[2].lstrip().startswith("assert") for f in frames
    )
    inner_in_repo = bool(frames) and frames[-1][0].startswith("/workspace/")
    if etype and repro_assert and inner_in_repo:
        return ReproOutcome(
            "other_error",
            exit_code,
            f"EXCEPTION_IN_REPOSITORY_UNCONFIRMED:{etype}: an exception is not by itself the reported defect "
            "(it may be the documented rejection of invalid input); make the reproducer fail with an explicit "
            "assertion about the public expected behaviour for an input consistent with the bug claim",
        )
    if etype:
        return ReproOutcome("other_error", exit_code, "EXCEPTION_OUTSIDE_ASSERTION")
    return ReproOutcome("other_error", exit_code, "NO_ASSERTION_FAILURE")
