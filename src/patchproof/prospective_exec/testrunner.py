"""Repository-aware public-test runner adapter for the prospective evaluation (prospective-testrunner-1).

Isolated from the stable product and historical code paths. Two approved profiles, both argument arrays executed by the existing
sandbox backend (network none, read-only mount, non-root, dropped capabilities, existing limits):

* pytest        : python -m pytest -p no:cacheprovider -q --tb=short -rf <targets>
* sympy_native  : python bin/test -C --no-colors <targets>

The profile is selected ONCE from the immutable baseline (a marker AND a bounded collection probe that shows the specific
`py.test` incompatibility), frozen before any repair generation, and used identically for baseline and candidate. It never
switches after a candidate failure. Entry-point and trusted test infrastructure files are hash-bound; a candidate that changes
them is rejected fail-closed. Parsers fail closed: unknown counts stay unknown (None), zero executed tests is never verified.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ADAPTER_VERSION = "prospective-testrunner-1"
PY_TEST_SIGNATURE = "module 'py' has no attribute 'test'"
NATIVE_ENTRY = "bin/test"
NATIVE_INFRA = ("bin/test", "sympy/utilities/runtests.py")  # trusted test infrastructure (hash-bound)
PYTEST_ARGV = ("python", "-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=short", "-rf")
NATIVE_ARGV = ("python", "bin/test", "-C", "--no-colors")
MAX_TARGETS, MAX_TARGET_LEN, MAX_EXCERPT, MAX_FAILURES = 3, 200, 600, 50
_TARGET_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*/test_[A-Za-z0-9_]+\.py$")


class RunnerError(RuntimeError):
    pass


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _no_symlink_path(root: Path, rel: str) -> Path:
    root = root.resolve()
    cur = root
    for part in Path(rel).parts:
        cur = cur / part
        if cur.is_symlink():
            raise RunnerError(f"symlink in path: {rel}")
    real = cur.resolve()
    if root != real and root not in real.parents:
        raise RunnerError(f"path escapes the snapshot: {rel}")
    if not real.is_file():
        raise RunnerError(f"not a regular file: {rel}")
    return real


def validate_targets(root: Path, targets: list[str]) -> tuple[str, ...]:
    """Targets must be existing regular test files inside the snapshot: no absolute paths, traversal, symlinks, options or shell syntax."""
    if not targets or len(targets) > MAX_TARGETS:
        raise RunnerError(f"expected 1-{MAX_TARGETS} targets")
    out = []
    for t in targets:
        if not isinstance(t, str) or len(t) > MAX_TARGET_LEN or t.startswith(("/", "-")) or ".." in Path(t).parts or not _TARGET_RE.fullmatch(t):
            raise RunnerError(f"target not permitted: {str(t)[:60]!r}")
        _no_symlink_path(Path(root), t)
        out.append(t)
    return tuple(out)


@dataclass(frozen=True)
class RunnerProfile:
    kind: str  # pytest | sympy_native
    argv_prefix: tuple[str, ...]
    image: str
    infra_sha256: dict[str, str] = field(default_factory=dict)
    selection_basis: str = ""
    adapter_version: str = ADAPTER_VERSION

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def argv(self, targets: tuple[str, ...]) -> list[str]:
        return [*self.argv_prefix, *targets]


def native_marker(snapshot: Path) -> dict[str, str] | None:
    """Immutable-baseline evidence that the native SymPy runner exists. A marker alone never authorizes execution."""
    try:
        files = {rel: _no_symlink_path(Path(snapshot), rel) for rel in NATIVE_INFRA}
        entry = files[NATIVE_ENTRY]
        text = entry.read_text("utf-8", "ignore")
        if entry.stat().st_size > 65536 or not text.startswith("#!") or "python" not in text.splitlines()[0] or "sympy.test(" not in text:
            return None
        return {rel: sha_file(p) for rel, p in files.items()}
    except (RunnerError, OSError):
        return None


def select_profile(backend: Any, snapshot: Path, reference_targets: list[str], image: str, *, timeout_s: int = 120) -> tuple[RunnerProfile, dict[str, Any]]:  # noqa: ANN401
    """Bounded compatibility probe on the BASELINE only (collect-only, read-only mount). Returns (frozen profile, probe record)."""
    targets = validate_targets(Path(snapshot), reference_targets)
    probe_argv = ["python", "-m", "pytest", "-p", "no:cacheprovider", "-q", "--collect-only", "--tb=line", *targets]
    r = backend.run(probe_argv, mount_dir=Path(snapshot), writable=False, timeout_s=timeout_s)
    text = (r.stdout or "") + "\n" + (r.stderr or "")
    sig = PY_TEST_SIGNATURE in text
    marker = native_marker(Path(snapshot))
    probe = {"probe_argv": probe_argv, "exit_code": r.exit_code, "timed_out": bool(r.timed_out), "py_test_signature": sig, "native_marker": bool(marker), "output_sha256": hashlib.sha256(text.encode()).hexdigest()}
    if r.exit_code == 2 and sig and marker:
        return RunnerProfile("sympy_native", NATIVE_ARGV, image, marker, "pytest collection fails with the py.test incompatibility on the baseline AND the native runner marker is present"), probe
    return RunnerProfile("pytest", PYTEST_ARGV, image, {}, "pytest collection probe did not show the py.test incompatibility" if not sig else "py.test signature without a valid native marker; pytest retained (fail closed)"), probe


def infra_unchanged(profile: RunnerProfile, workspace: Path) -> list[str]:
    """Files whose hash differs from the frozen profile in `workspace` (empty = unchanged). Missing or symlinked files count as changed."""
    bad = []
    for rel, h in profile.infra_sha256.items():
        try:
            if sha_file(_no_symlink_path(Path(workspace), rel)) != h:
                bad.append(rel)
        except (RunnerError, OSError):
            bad.append(rel)
    return bad


# ------------------------------------------------------------------ parsing (deterministic, fail closed)
_SUMMARY_NATIVE = re.compile(r"tests finished:(.*?)in [\d.]+ seconds", re.S)
_CNT = re.compile(r"(\d+) ([a-z ]+?)(?:,|$)")
_NATIVE_FAIL_HDR = re.compile(r"^_{3,} +(\S+?(?::\S+)?) +_{3,}$", re.M)
_NATIVE_FILE = re.compile(r"^(\S+\.py)\[(\d+|\?)\]", re.M)
_PYTEST_SUMMARY = re.compile(r"^(?:=+ )?((?:\d+ \w+(?:, )?)+(?: \([\d:]+\))?) in [\d.]+s", re.M)


def _clean_id(s: str) -> str:
    return re.sub(r"^/workspace/", "", s)[:200]


def _result(outcome: str, exit_code: int | None, **kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"outcome": outcome, "exit_code": exit_code, "executed": None, "passed": 0, "passed_known": False, "failed": [], "failed_count": None, "skipped": None, "expected_failures": None,
                            "errors": [], "complete": False, "timed_out": False, "targets_seen": []}  # fmt: skip
    base.update(kw)
    return base


def _words(text: str) -> dict[str, int] | None:
    counts: dict[str, int] = {}
    for n, w in _CNT.findall(re.sub(r"\s+", " ", text).strip()):
        counts[w.strip()] = counts.get(w.strip(), 0) + int(n)
    return counts or None


def parse_native(output: str, exit_code: int | None, timed_out: bool, targets: tuple[str, ...]) -> dict[str, Any]:
    if timed_out or exit_code is None:
        return _result("timed_out", exit_code, timed_out=True)
    m = _SUMMARY_NATIVE.search(output)
    if not m:
        return _result("environment_error" if "Traceback" in output else "unparseable", exit_code, errors=["NO_SUMMARY"])
    counts = _words(m.group(1))
    known = {"passed", "failed", "skipped", "expected to fail", "exceptions", "unexpectedly passed"}
    if counts is None or set(counts) - known:
        return _result("unparseable", exit_code, errors=["UNKNOWN_SUMMARY_TOKENS"])
    passed, failed, exc = counts.get("passed", 0), counts.get("failed", 0), counts.get("exceptions", 0)
    xpass = counts.get("unexpectedly passed", 0)
    files = {p: n for p, n in _NATIVE_FILE.findall(output)}
    seen = sorted(t for t in targets if t in files)
    ids = [_clean_id(h) for h in _NATIVE_FAIL_HDR.findall(output) if not set(h) <= {"_"}][:MAX_FAILURES]
    coll = "Failed to import" in output
    common = dict(executed=passed + failed + exc, passed=passed, passed_known=True, skipped=counts.get("skipped", 0), expected_failures=counts.get("expected to fail", 0), failed=ids, failed_count=failed + exc + xpass,
                  complete=True, targets_seen=seen)  # fmt: skip
    if coll:
        return _result("collection_error", exit_code, **common, errors=["COLLECTION_ERROR"])
    if failed + exc + xpass > 0:
        return _result("failed" if exit_code != 0 else "unparseable", exit_code, **common)
    if exit_code != 0:
        return _result("environment_error", exit_code, **common, errors=["NONZERO_EXIT_WITHOUT_FAILURES"])
    if passed == 0:
        return _result("not_executed", exit_code, **common)
    if set(seen) != set(targets):
        return _result("unparseable", exit_code, **common, errors=["TARGET_NOT_EXECUTED"])
    return _result("passed", exit_code, **common)


def parse_pytest_strict(output: str, exit_code: int | None, timed_out: bool, targets: tuple[str, ...]) -> dict[str, Any]:
    if timed_out or exit_code is None:
        return _result("timed_out", exit_code, timed_out=True)
    if exit_code == 5:
        return _result("not_executed", exit_code, executed=0, passed_known=True)
    m = _PYTEST_SUMMARY.search(output)
    failed_ids = sorted(set(re.findall(r"^FAILED (\S+)", output, re.M)))[:MAX_FAILURES]
    err_ids = sorted(set(re.findall(r"^ERROR (\S+)", output, re.M)))[:MAX_FAILURES]
    if exit_code not in (0, 1):
        return _result("environment_error", exit_code, errors=[("COLLECTION_ERROR" if err_ids else "RUNNER_ERROR")], failed=err_ids)
    if not m:
        return _result("unparseable", exit_code, errors=["NO_SUMMARY"])
    counts = _words(m.group(1).split(" (")[0])
    known = {"passed", "failed", "skipped", "xfailed", "xpassed", "error", "errors", "deselected", "warning", "warnings"}
    if counts is None or set(counts) - known:
        return _result("unparseable", exit_code, errors=["UNKNOWN_SUMMARY_TOKENS"])
    passed, failed = counts.get("passed", 0), counts.get("failed", 0) + counts.get("error", 0) + counts.get("errors", 0)
    common = dict(executed=passed + failed, passed=passed, passed_known=True, failed=failed_ids or err_ids, failed_count=failed, skipped=counts.get("skipped", 0), expected_failures=counts.get("xfailed", 0), complete=True, targets_seen=None)  # pytest -q output does not name files: unknown, not empty
    if exit_code == 1 or failed:
        return _result("failed" if exit_code == 1 else "unparseable", exit_code, **common)
    return _result("passed" if passed > 0 else "not_executed", exit_code, **common)


def parse(profile: RunnerProfile, output: str, exit_code: int | None, timed_out: bool, targets: tuple[str, ...]) -> dict[str, Any]:
    return (parse_native if profile.kind == "sympy_native" else parse_pytest_strict)(output, exit_code, timed_out, targets)


def sanitize_excerpt(text: str, limit: int = MAX_EXCERPT) -> str:
    """Bounded, sanitized tail of untrusted repository output: no absolute paths, secrets or control characters."""
    t = re.sub(r"(?:/Users|/home|/private|/var|/tmp)/\S+", "[path]", text.replace("/workspace/", "[ws]/"))
    t = re.sub(r"(?i)(sk-[A-Za-z0-9_-]{8,}|bearer\s+\S+|api[_-]?key\S*)", "[redacted]", t)
    t = "".join(ch if ch.isprintable() or ch == "\n" else " " for ch in t)
    return t[-limit:]


def run_profile(backend: Any, profile: RunnerProfile, workspace: Path, targets: list[str], *, snapshot: Path, timeout_s: int, label: str = "") -> tuple[dict[str, Any], dict[str, Any]]:  # noqa: ANN401
    """-> (parsed result, bounded sanitized diagnostic record). Never raises for test or infrastructure failures; persistence is the caller's job."""
    import time

    t0 = time.monotonic()
    rec: dict[str, Any] = {"label": label, "runner": profile.kind, "profile_sha256": profile.digest(), "adapter_version": ADAPTER_VERSION, "targets": [], "argv_prefix": list(profile.argv_prefix), "truncated": False}
    try:
        valid = validate_targets(Path(snapshot), targets)
    except RunnerError as exc:
        res = _result("not_executed", None, errors=["TARGET_REJECTED"])
        return res, {**rec, "classification": "target_rejected", "detail": sanitize_excerpt(str(exc), 120), "parsed": _public(res)}
    rec["targets"] = list(valid)
    changed = infra_unchanged(profile, Path(workspace)) if profile.infra_sha256 else []
    if changed:
        res = _result("environment_error", None, errors=["RUNNER_INFRASTRUCTURE_MODIFIED"])
        return res, {**rec, "classification": "infrastructure_failure", "detail": "runner infrastructure differs from the frozen profile: " + ",".join(changed)[:160], "parsed": _public(res)}
    r = backend.run(profile.argv(valid), mount_dir=Path(workspace), writable=False, timeout_s=timeout_s)
    out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")
    res = parse(profile, out, r.exit_code, bool(r.timed_out), valid)
    cls = "pass" if res["outcome"] == "passed" else "test_failure" if res["outcome"] == "failed" else "timeout" if res["outcome"] == "timed_out" else "unverifiable" if res["outcome"] in ("not_executed", "unparseable") else "infrastructure_failure"
    rec.update(classification=cls, duration_s=round(time.monotonic() - t0, 2), output_sha256=hashlib.sha256(out.encode()).hexdigest(), output_chars=len(out), truncated=bool(getattr(r, "truncated", False)), parsed=_public(res),
               excerpt=sanitize_excerpt(out) if cls not in ("pass",) else "")  # fmt: skip
    return res, rec


def _public(res: dict[str, Any]) -> dict[str, Any]:
    keys = ("outcome", "exit_code", "executed", "passed", "passed_known", "failed_count", "skipped", "expected_failures", "complete", "timed_out", "errors", "targets_seen")
    return {**{k: res.get(k) for k in keys}, "failures": list(res.get("failed", []))[:MAX_FAILURES]}


__all__ = ["ADAPTER_VERSION", "RunnerError", "RunnerProfile", "infra_unchanged", "native_marker", "parse", "parse_native", "parse_pytest_strict", "run_profile", "sanitize_excerpt", "select_profile", "validate_targets"]
_ = os
