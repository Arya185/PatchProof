#!/usr/bin/env python3
"""Release audit (Phase 9.6A): classifies every candidate file, builds the explicit publication allowlist and scans it for sensitive content.
Never stages anything. Usage: release_audit.py OUT_DIR [--base REF] [--with-env-needles]
`--with-env-needles` additionally loads the repository .env values IN MEMORY ONLY (never printed or stored) to search for exact credential values; it must be run
outside the validation sandbox (which denies .env reads) and makes no network request. Without it the scan is pattern-based and sandbox-safe."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CLASSES = {1: "public implementation", 2: "public test", 3: "public experiment harness", 4: "public sanitized evidence", 5: "public documentation", 6: "public dashboard asset", 7: "local-only artifact", 8: "excluded private or sensitive artifact"}
GENERATED = re.compile(r"(^|/)(node_modules|__pycache__|dist|dist-static|dist-offline|dist-check|\.pytest_cache|\.ruff_cache|\.vite)(/|$)|\.pyc$|\.DS_Store$")
PRIVATE = re.compile(r"(^|/)(\.env(\..*)?|product_data|workspaces|trusted|cache|index|runs|audit|logs|prospective|PatchProof-Evaluator)(/|$)|\.sqlite$|\.db$")
# Scanner exceptions: deliberately narrow (path + pattern + allowed excerpt prefixes), each documented, and reported in the scan output. An exact .env credential
# value is NEVER excepted, and any excerpt outside the allowed prefixes is still a finding.
SCANNER_EXCEPTIONS = [
    {"path": "tests/unit/test_release_audit.py", "patterns": ["host_path", "authorization_header", "private_key", "email_address", "dotenv_line", "sk_token"],
     "allowed_excerpts": ["/Users/someone", "/private/var/", "Authorization: Bearer abcdefghijklmnop", "-----BEGIN RSA PRIVATE KEY-----", "someone@gmail.com", "SIE_API_KEY=", "sk-aaaa"],
     "reason": "synthetic strings that exercise the scanner's own patterns; none is a real credential, path or address"},
    {"path": "scripts/release_audit.py", "patterns": ["host_path", "authorization_header", "private_key", "email_address"], "allowed_excerpts": ["/Users/someone", "/private/var/", "Authorization: Bearer abcdefghijklmnop", "-----BEGIN RSA PRIVATE KEY-----", "someone@gmail.com"],
     "reason": "the exception table itself must spell out the synthetic strings it allows; none is a real credential, path or address"},
    {"path": "scripts/validate_isolated.py", "patterns": ["host_path"], "allowed_excerpts": ["/private/var/"], "reason": "regular expression that sanitizes temporary-directory paths out of the isolation report; not a host path"},
]
INTERMEDIATE = re.compile(r"/(scan_preview|pattern_scan)/")
LOCAL_ONLY = ("evidence/finalist/phase9_5/validation_outputs/first_attempt_log_isolation_blocked_dotenv_read.txt", "evidence/finalist/phase9_5/validation_outputs/.probe")


def classify(p: str) -> tuple[int, str]:
    if re.search(r"/screenshots/finalist-full-", p):
        return 7, "byte-identical duplicate of the viewport screenshot; retained locally"
    if INTERMEDIATE.search("/" + p):
        return 7, "intermediate scan output; retained locally, not published"
    if p in LOCAL_ONLY:
        return 7, "diagnostic log of a fail-closed validation attempt; kept locally"
    if PRIVATE.search(p):
        return 8, "private runtime/evaluation data"
    if GENERATED.search(p):
        return 7, "generated build or cache output (regenerable)"
    if p.startswith("src/") or p.startswith("scripts/") or p == ".gitignore":
        return 1, ""
    if p.startswith("tests/") or re.search(r"dashboard/src/.*\.test\.tsx?$", p):
        return 2, ""
    if p.startswith("experiments/"):
        return 3, ""
    if p.startswith("evidence/finalist/"):
        return 4, ""
    if p.startswith("docs/") or p in ("README.md", "FINALIST.md", "SUBMISSION.md", "DEMO_SCRIPT.md"):
        return 5, ""
    if p.startswith("dashboard/"):
        return 6, ""
    return 7, "not part of the Phase 9 publication set"


PATTERNS = {"host_path": r"/Users/[A-Za-z0-9_.-]+|/private/(?:var|tmp)/|/home/[a-z]+/|C:\\\\Users\\\\", "authorization_header": r"(?i)authorization\s*[:=]\s*[\"']?(?:bearer|basic)\s+\S{8,}", "bearer_token": r"(?i)bearer\s+[A-Za-z0-9._\-]{20,}",
            "api_key_assignment": r"(?i)(api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*[\"'][A-Za-z0-9._\-]{16,}[\"']", "sk_token": r"\bsk-[A-Za-z0-9]{20,}", "private_key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
            "email_address": r"[A-Za-z0-9._%+-]+@(?:gmail|outlook|yahoo|hotmail)\.com", "dotenv_line": r"(?m)^(SIE_API_KEY|LLM_API_KEY|SIE_KEY)\s*="}


def excepted(path: str, pattern: str, excerpt: str) -> dict | None:
    for e in SCANNER_EXCEPTIONS:
        if e["path"] == path and pattern in e["patterns"] and any(excerpt.startswith(a) for a in e["allowed_excerpts"]):
            return e
    return None


def git_candidates() -> list[str]:
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=REPO, capture_output=True, text=True, check=True).stdout.splitlines()
    paths = {ln[3:].strip().strip(chr(34)) for ln in out if not ln.startswith("D ") and not ln.startswith(" D")}
    if "--base" in sys.argv:  # also include everything already committed since the base ref (the whole release, not just the uncommitted remainder)
        base = sys.argv[sys.argv.index("--base") + 1]
        paths |= set(subprocess.run(["git", "diff", "--name-only", "--diff-filter=AM", base, "HEAD"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split())
    # evidence logs are gitignored by the repository's `*.log` rule but are listed in digest manifests or are Phase 9 evidence: they are candidates and must be force-added by explicit path
    ign = subprocess.run(["git", "ls-files", "--others", "--ignored", "--exclude-standard", "--", "evidence/finalist"], cwd=REPO, capture_output=True, text=True, check=True).stdout.splitlines()
    return sorted(paths | {x for x in ign if x.endswith(".log")})


def env_needles() -> list[str]:
    vals = []
    for f in (REPO / ".env",):
        if f.exists():
            for line in f.read_text().splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    v = line.split("=", 1)[1].strip().strip("\"'")
                    if len(v) >= 8:
                        vals.append(v)
    return vals


def main() -> int:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    needles = env_needles() if "--with-env-needles" in sys.argv else []
    rows, excluded = [], []
    for p in git_candidates():
        f = REPO / p
        if f.is_dir():
            continue
        c, why = classify(p)
        if c >= 7:
            excluded.append({"path": p, "class": CLASSES[c], "reason": why})
            continue
        try:
            digest = hashlib.sha256(f.read_bytes()).hexdigest()
        except PermissionError:  # a blocked historical entry point inside the isolation sandbox (git status may report it as modified because it cannot hash it); never a release candidate
            excluded.append({"path": p, "class": CLASSES[7], "reason": "unreadable inside the isolation sandbox (blocked historical entry point); not a release file"})
            continue
        rows.append({"path": p, "class": CLASSES[c], "size": f.stat().st_size, "sha256": digest, **({"stage_with": "git add -f (gitignored *.log)"} if subprocess.run(["git", "check-ignore", "-q", p], cwd=REPO).returncode == 0 else {})})
    findings, review = [], []
    applied: dict[tuple[str, str], int] = {}
    for r in rows:
        data = (REPO / r["path"]).read_bytes()
        if r["path"].endswith((".png", ".jpg", ".mp4")):
            continue
        t = data.decode("utf-8", "replace")
        for name, pat in PATTERNS.items():
            for m in re.finditer(pat, t):
                ex = excepted(r["path"], name, m.group(0))
                if ex:
                    applied[(r["path"], name)] = applied.get((r["path"], name), 0) + 1
                else:
                    findings.append({"path": r["path"], "pattern": name, "excerpt": m.group(0)[:60]})
        for n in needles:
            if n in t:
                findings.append({"path": r["path"], "pattern": "exact .env value present", "excerpt": "<redacted>"})
        if "diff --git" in t:
            review.append({"path": r["path"], "note": "contains a unified diff (check it is a public toy-fixture patch, not an official solution)"})
        if r["size"] > 1_000_000:
            review.append({"path": r["path"], "note": f"large file ({r['size']:,} bytes)"})
    classes: dict[str, int] = {}
    for r in rows:
        classes[r["class"]] = classes.get(r["class"], 0) + 1
    doc = {"candidates": len(rows) + len(excluded), "allowlist_count": len(rows), "by_class": classes, "excluded_count": len(excluded), "env_value_needle_scan": bool(needles), "env_needles_checked": len(needles), "sensitive_findings": findings, "review_notes": review, "scanner_exceptions_applied": [{"path": k[0], "pattern": k[1], "matches": v, "reason": excepted(k[0], k[1], next(a for e in SCANNER_EXCEPTIONS if e["path"] == k[0] for a in e["allowed_excerpts"])) ["reason"]} for k, v in sorted(applied.items())], "ok": not findings}
    (out / "release_allowlist.json").write_text(json.dumps({"allowlist": rows, "summary": {k: v for k, v in doc.items() if k != "sensitive_findings"}}, indent=1, sort_keys=True))
    (out / "excluded_artifacts.json").write_text(json.dumps(excluded, indent=1, sort_keys=True))
    (out / "sensitive_scan.json").write_text(json.dumps(doc, indent=1, sort_keys=True))
    print("ALLOWLIST", len(rows), classes, "EXCLUDED", len(excluded), "FINDINGS", len(findings), "REVIEW", len(review))
    for f in findings[:15]:
        print("  FINDING", f)
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
