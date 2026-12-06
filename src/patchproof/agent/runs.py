"""Per-run artefact store (outside every sandbox mount except the read-only /repro dir)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from patchproof.redact import redact_obj


class RunStore:
    def __init__(self, runs_dir: Path, run_id: str) -> None:
        if not run_id or "/" in run_id or ".." in run_id or run_id.startswith("."):
            raise ValueError("invalid run id")
        self.dir = Path(runs_dir) / run_id
        self.run_id = run_id

    @property
    def repro_dir(self) -> Path:
        return self.dir / "repro"

    def create(self) -> None:
        if self.dir.exists():
            raise FileExistsError(f"run {self.run_id} already exists")
        self.dir.mkdir(parents=True)

    def write_json(self, name: str, obj: Any) -> Path:
        path = self.dir / name
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(redact_obj(obj), indent=2, sort_keys=True, default=str))
        tmp.replace(path)
        return path

    def read_json(self, name: str) -> Any:
        return json.loads((self.dir / name).read_text())

    def append_transcript(self, entry: dict[str, Any]) -> None:
        with (self.dir / "transcript.jsonl").open("a") as fh:
            fh.write(json.dumps(redact_obj(entry), default=str) + "\n")

    def exists(self, name: str) -> bool:
        return (self.dir / name).exists()
