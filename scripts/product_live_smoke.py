"""One bounded LIVE product run on the controlled median fixture (not a historical benchmark). Single attempt, no retries."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests/product/fixtures"))
import median_fixture as fx  # noqa: E402

from patchproof.config import Settings  # noqa: E402
from patchproof.product.config import ProductConfig  # noqa: E402
from patchproof.product.ingest import Acquirer  # noqa: E402
from patchproof.product.runtime import ProductRuntime, independent_check  # noqa: E402


def main() -> int:
    src = Path(tempfile.mkdtemp(prefix="pp-fixture-")) / "medianlib"
    fx.write_repo(src)
    g = ["git", "-c", "user.name=fixture", "-c", "user.email=f@f", "-c", "commit.gpgsign=false"]
    for cmd in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "controlled product integration fixture"]):
        subprocess.run([*g, *cmd], cwd=src, check=True, capture_output=True)  # noqa: S603
    cfg = ProductConfig(allowed_git_protocols="file", acquisition_timeout_s=60)
    res = Acquirer(cfg, remote_for=lambda r: str(src), check_dns=False).ingest("https://github.com/product/medianlib", None, fx.DEFECT)
    rt = ProductRuntime(res.paths, res.case, Settings(), mode="sie", live=True, max_output_tokens=15_000, max_requests=40, max_seconds=600, max_credits=8000)
    rep = rt.run()
    ind = independent_check(rt, fx.INDEPENDENT_CHECK) if rep.candidate_sha256 else None
    out = {"job": res.paths.job_id, "report": json.loads(rep.model_dump_json()), "independent_correctness_not_fed_back": ind}
    (res.paths.root / "report" / "live_smoke_summary.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: out["report"][k] for k in ("job_id", "final_status", "status_detail", "candidate_sha256", "frozen_suite_digest", "ecv_preparation", "ecv_verification", "public_tests", "api_usage", "duration_s", "stages")}, indent=1, default=str))
    print("INDEPENDENT:", ind)
    return 0


if __name__ == "__main__":
    sys.exit(main())
