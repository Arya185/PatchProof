"""Trusted adapter around the installed SWE-bench harness (pinned: 3.0.17).

Separation rules enforced by the types here:
* `InfraValidationResult` (gold-patch infrastructure checks) and `HeldOutResult` (candidate
  grading) are distinct, and neither carries test names, traces, diffs or log text.
* Harness logs/reports are written under `trusted/evaluation/<run_id>/`, which is never
  mounted into the repair sandbox and never read back by this module beyond counters/IDs.
* `HeldOutResult.agent_feedback()` always returns None: held-out outcomes must not drive
  iterative repair.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import shutil
import subprocess  # noqa: S404
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from patchproof.errors import EvaluationError
from patchproof.tools.docker_backend import docker_available


@dataclass(frozen=True)
class EnvCheck:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class InfraValidationResult:
    """Outcome of a gold-patch infrastructure validation. NOT an agent result."""

    kind: str = field(default="infrastructure_validation_gold", init=False)
    run_id: str = ""
    instance_id: str = ""
    resolved: bool = False
    status: str = "not_run"  # resolved | unresolved | error | timeout | not_run
    swebench_version: str = ""
    duration_s: float = 0.0
    run_dir: str = ""
    returncode: int | None = None


@dataclass(frozen=True)
class HeldOutResult:
    """Candidate grading outcome. Counters only; never exposes held-out specifics."""

    kind: str = field(default="agent_heldout_grading", init=False)
    run_id: str = ""
    instance_id: str = ""
    candidate_patch_sha256: str = ""
    resolved: bool = False
    status: str = "not_run"
    swebench_version: str = ""
    duration_s: float = 0.0

    def agent_feedback(self) -> None:
        return None


def deterministic_run_id(kind: str, instance_id: str, patch_sha256: str, dataset: str, version: str,
                         nonce: str = "") -> str:  # fmt: skip
    key = "|".join([kind, instance_id, patch_sha256, dataset, version, nonce])
    return f"pp-{kind}-{instance_id.split('__')[-1]}-{hashlib.sha256(key.encode()).hexdigest()[:8]}"


class SWEBenchAdapter:
    def __init__(
        self,
        trusted_dir: Path,
        *,
        dataset: str = "SWE-bench/SWE-bench_Verified",
        namespace: str = "",
        expected_version: str = "3.0.17",
        timeout_s: int = 1800,
        max_workers: int = 1,
    ) -> None:
        self.trusted_dir = Path(trusted_dir)
        self.dataset = dataset
        self.namespace = namespace
        self.expected_version = expected_version
        self.timeout_s = timeout_s
        self.max_workers = max_workers

    # ------------------------------------------------------------------ checks
    def installed_version(self) -> str | None:
        try:
            return importlib.metadata.version("swebench")
        except importlib.metadata.PackageNotFoundError:
            return None

    def dataset_cache_present(self) -> EnvCheck:
        """Directory-existence check only; dataset rows (which hold reference answers) are
        never opened or parsed here."""
        import os

        hf_home = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
        slug = "datasets--" + self.dataset.replace("/", "--")
        hub = hf_home / "hub" / slug
        legacy = hf_home / "datasets" / self.dataset.replace("/", "___")
        ok = hub.exists() or legacy.exists()
        return EnvCheck(
            "dataset_cache",
            ok,
            "present (not opened)" if ok else "not cached; harness will download",
        )

    def check_environment(self) -> list[EnvCheck]:
        checks: list[EnvCheck] = []
        ver = self.installed_version()
        checks.append(
            EnvCheck(
                "swebench_version",
                ver == self.expected_version,
                f"installed={ver} expected={self.expected_version}",
            )
        )
        ok, detail = docker_available()
        checks.append(EnvCheck("docker", ok, detail))
        checks.append(EnvCheck("platform", True, f"{platform.system()} {platform.machine()}"))
        checks.append(self.dataset_cache_present())
        free_gb = shutil.disk_usage(self.trusted_dir.parent).free / 1e9
        checks.append(
            EnvCheck("disk_free_gb", free_gb > 20, f"{free_gb:.1f} GB free (>20 recommended)")
        )
        checks.append(
            EnvCheck(
                "harness_workers",
                self.max_workers == 1,
                f"max_workers={self.max_workers} (Apple Silicon: 1)",
            )
        )
        return checks

    # ------------------------------------------------------------------ running
    def _command(self, instance_id: str, predictions: str, run_id: str) -> list[str]:
        return [
            sys.executable, "-m", "swebench.harness.run_evaluation",
            "--dataset_name", self.dataset,
            "--instance_ids", instance_id,
            "--predictions_path", predictions,
            "--max_workers", str(self.max_workers),
            "--timeout", str(self.timeout_s),
            "--namespace", self.namespace,
            "--run_id", run_id,
        ]  # fmt: skip

    def _run(
        self, instance_id: str, predictions: str, run_id: str, model_name: str
    ) -> tuple[str, float, int | None, Path]:
        run_dir = self.trusted_dir / "evaluation" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        cmd = self._command(instance_id, predictions, run_id)
        t0 = time.perf_counter()
        log = run_dir / "harness_stdout_stderr.log"  # trusted-only; never shown to the agent
        try:
            with log.open("wb") as fh:
                proc = subprocess.run(
                    cmd, cwd=run_dir, stdout=fh, stderr=subprocess.STDOUT,
                    timeout=self.timeout_s * 2 + 1800, check=False,
                )  # fmt: skip
            rc: int | None = proc.returncode
            timed_out = False
        except subprocess.TimeoutExpired:
            rc, timed_out = None, True
        dur = round(time.perf_counter() - t0, 1)
        status = (
            "timeout"
            if timed_out
            else self._status_from_report(run_dir, model_name, run_id, instance_id)
        )
        return status, dur, rc, run_dir

    @staticmethod
    def _status_from_report(run_dir: Path, model_name: str, run_id: str, instance_id: str) -> str:
        report = run_dir / f"{model_name.replace('/', '__')}.{run_id}.json"
        if not report.exists():
            return "error"
        data = json.loads(report.read_text())
        # Only IDs and counters are read, never per-test details.
        if instance_id in data.get("resolved_ids", []):
            return "resolved"
        if instance_id in data.get("unresolved_ids", []):
            return "unresolved"
        return "error"

    def run_gold(self, instance_id: str, nonce: str = "") -> InfraValidationResult:
        """INFRASTRUCTURE VALIDATION ONLY. Uses reference patches inside the harness; nothing
        about them is returned."""
        ver = self.installed_version()
        if ver != self.expected_version:
            raise EvaluationError(
                f"SWE-bench {ver} installed; expected pinned {self.expected_version}"
            )
        run_id = deterministic_run_id("gold", instance_id, "gold", self.dataset, ver, nonce)
        status, dur, rc, run_dir = self._run(instance_id, "gold", run_id, "gold")
        return InfraValidationResult(
            run_id=run_id, instance_id=instance_id, resolved=status == "resolved", status=status,
            swebench_version=ver, duration_s=dur, run_dir=str(run_dir), returncode=rc,
        )  # fmt: skip

    def evaluate_candidate(self, instance_id: str, patch_text: str, model_name: str = "patchproof",
                           nonce: str = "") -> HeldOutResult:  # fmt: skip
        """Held-out grading of a candidate patch. Result must not be fed back to the agent."""
        ver = self.installed_version()
        if ver != self.expected_version:
            raise EvaluationError(
                f"SWE-bench {ver} installed; expected pinned {self.expected_version}"
            )
        sha = hashlib.sha256(patch_text.encode()).hexdigest()
        run_id = deterministic_run_id("cand", instance_id, sha, self.dataset, ver, nonce)
        run_dir = self.trusted_dir / "evaluation" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        preds = run_dir / "predictions.jsonl"
        preds.write_text(
            json.dumps(
                {
                    "instance_id": instance_id,
                    "model_name_or_path": model_name,
                    "model_patch": patch_text,
                }
            )
            + "\n"
        )
        status, dur, _, _ = self._run(instance_id, str(preds), run_id, model_name)
        return HeldOutResult(
            run_id=run_id, instance_id=instance_id, candidate_patch_sha256=sha,
            resolved=status == "resolved", status=status, swebench_version=ver, duration_s=dur,
        )  # fmt: skip


def result_to_public_dict(res: Any) -> dict[str, Any]:
    from dataclasses import asdict

    return asdict(res)
