"""Offline census of documentation-example grammar compatibility (no execution, no model calls). Usage: census_oracle_expressibility.py SNAPSHOT_DIR OUT.json [--expect-sha256 HEX]"""

import argparse
import json
from pathlib import Path

from patchproof.ecv_next4.census import run

ap = argparse.ArgumentParser()
ap.add_argument("snapshot", type=Path)
ap.add_argument("out", type=Path)
ap.add_argument("--expect-sha256")
a = ap.parse_args()
r = run(a.snapshot, a.expect_sha256)
a.out.parent.mkdir(parents=True, exist_ok=True)
a.out.write_text(json.dumps(r, indent=1, sort_keys=True) + "\n")
print(r["result_digest_sha256"], r["runtime_seconds"])
