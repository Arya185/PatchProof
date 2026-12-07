"""Dependency policy. Nothing is installed or executed; manifests are parsed as text only."""

from __future__ import annotations

import re
from pathlib import Path

PROVISIONED = frozenset({"pytest", "mpmath"})  # the only third-party packages in the trusted sandbox image
_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _names(lines: list[str]) -> set[str]:
    out = set()
    for ln in lines:
        ln = ln.split("#", 1)[0].strip()
        if not ln or ln.startswith(("-", "git+", "http")):
            if ln:
                out.add(ln[:40])  # flag option/URL lines as unprovisioned
            continue
        m = _REQ.match(ln)
        if m:
            out.add(m.group(1).lower().replace("_", "-"))
    return out


def check_environment(snapshot: Path) -> dict[str, object]:
    """SUPPORTED_NO_THIRD_PARTY_DEPS | UNSUPPORTED_ENVIRONMENT | UNVERIFIED_ENVIRONMENT. Never claims general support."""
    declared: set[str] = set()
    opaque: list[str] = []
    for f in snapshot.glob("requirements*.txt"):
        declared |= _names(f.read_text("utf-8", "replace").splitlines())
    pp = snapshot / "pyproject.toml"
    if pp.is_file():
        txt = pp.read_text("utf-8", "replace")
        m = re.search(r"^dependencies\s*=\s*\[(.*?)\]", txt, re.S | re.M)
        if m:
            declared |= _names(re.findall(r"""["']([^"']+)["']""", m.group(1)))
        if "[build-system]" in txt or "[tool.poetry" in txt:
            opaque.append("pyproject.toml build configuration (not executed)")
    for name in ("setup.py", "setup.cfg"):
        if (snapshot / name).is_file():
            txt = (snapshot / name).read_text("utf-8", "replace")
            if "install_requires" in txt:
                m = re.search(r"install_requires\s*=\s*\[(.*?)\]", txt, re.S)
                if m:
                    declared |= _names(re.findall(r"""["']([^"']+)["']""", m.group(1)))
                else:
                    opaque.append(f"{name} install_requires not statically parseable")
    missing = sorted(d for d in declared if d not in PROVISIONED)
    if missing:
        return {"status": "UNSUPPORTED_ENVIRONMENT", "reason": "declared dependencies are not provisioned in the offline sandbox", "unprovisioned": missing[:30]}
    if opaque:
        return {"status": "UNVERIFIED_ENVIRONMENT", "reason": "; ".join(opaque), "unprovisioned": []}
    return {"status": "SUPPORTED_NO_THIRD_PARTY_DEPS", "reason": "no third-party dependency declared (importability of the package itself is not checked)", "unprovisioned": []}
