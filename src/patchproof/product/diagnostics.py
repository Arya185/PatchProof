"""Sanitized, job-scoped product diagnostics. Hashes and lengths of provider text, never the text itself."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

MAX_RECORDS = 400
MAX_FILE_BYTES = 256 * 1024
_SECRET = re.compile(r"(sk-[A-Za-z0-9]{8,}|Bearer\s+[A-Za-z0-9._-]{8,}|api[_-]?key\s*[:=]\s*\S+)", re.I)


def digest(text: str) -> dict[str, Any]:
    return {"sha256": hashlib.sha256(text.encode()).hexdigest(), "chars": len(text)}


def scrub(obj: Any, depth: int = 0) -> Any:
    """Drop secret-looking strings and clip long ones; diagnostics carry codes, counts and hashes."""
    if depth > 6:
        return None
    if isinstance(obj, str):
        return "[redacted]" if _SECRET.search(obj) else obj[:300]
    if isinstance(obj, dict):
        return {str(k)[:60]: scrub(v, depth + 1) for k, v in list(obj.items())[:60]}
    if isinstance(obj, (list, tuple)):
        return [scrub(v, depth + 1) for v in list(obj)[:60]]
    return obj


class DiagnosticsLog:
    """Append-only JSONL under the job's report directory, bounded in records and bytes."""

    def __init__(self, directory: Path, name: str) -> None:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = directory / name
        self.n = 0

    def add(self, **record: Any) -> None:
        if self.n >= MAX_RECORDS or (self.path.exists() and self.path.stat().st_size > MAX_FILE_BYTES):
            return
        self.n += 1
        with self.path.open("a") as fh:
            fh.write(json.dumps(scrub(record), sort_keys=True) + "\n")
        self.path.chmod(0o600)


def write_json(directory: Path, name: str, obj: Any) -> Path:
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    p = directory / name
    p.write_text(json.dumps(scrub(obj), indent=1, sort_keys=True))
    p.chmod(0o600)
    return p
