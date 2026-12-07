"""Fixed synthetic repository for retrieval mechanism tests and the integrated workflow. Relevance set predeclared BEFORE any comparison was run."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from patchproof.registry import CaseRecord

SHA = "d" * 40
CASE_ID = "syn__statslib-1"
EVEN = "For an even-length sorted sequence, the median is the arithmetic mean of the two middle elements."
ISSUE = "median() returns the upper middle element for even-length input instead of the mean of the two middle elements."
BASE_STATS = "def median(x):\n    s = sorted(x)\n    n = len(s)\n    if n % 2 == 1:\n        return s[n // 2]\n    return s[n // 2]\n\n\ndef mean(x):\n    return sum(x) / len(x)\n"
FILES = {
    "pkg/__init__.py": "",
    "pkg/stats.py": BASE_STATS,
    "pkg/report.py": "from pkg.stats import median\n\n\ndef typical(values):\n    \"\"\"Summarise a sample.\"\"\"\n    return {'center': median(values), 'n': len(values)}\n",
    "pkg/dyn.py": "import pkg.stats as stats\n\n\ndef lookup(name):\n    return getattr(stats, name)\n\n\ndef pick():\n    return lookup('median')\n",
    "pkg/layout.py": "def middle_element(items):\n    \"\"\"Return the middle element of a layout row (mean width of the two middle elements is NOT computed).\"\"\"\n    return items[len(items) // 2]\n",
    "pkg/textutil.py": "def upper_first(s):\n    return s[:1].upper() + s[1:]\n\n\ndef element_count(xs):\n    return len(xs)\n",
    "pkg/tests/__init__.py": "",
    "pkg/tests/test_stats.py": "from pkg.stats import median\n\n\ndef test_single():\n    assert median([5]) == 5\n\n\ndef test_constant():\n    assert median([7, 7, 7]) == 7\n",
    "docs/stats.md": "# Statistics\n\n" + EVEN + "\n\nFor an odd-length sequence, the median is the middle element.\n",
    "docs/stats_copy.md": "# Statistics (mirror)\n\n" + EVEN + "\n",
    "docs/changelog.md": "# Changelog\n\n- element handling in layout refined\n- mean width reporting added\n",
    "README.rst": "statslib: tiny statistics helpers\n",
}
# predeclared relevance: (path, symbol-or-None)
RELEVANT = {("pkg/stats.py", "median"), ("pkg/report.py", "typical"), ("pkg/tests/test_stats.py", None), ("docs/stats.md", None)}
STRUCTURAL = {("pkg/report.py", "typical"), ("pkg/tests/test_stats.py", None)}  # reachable only through structure from the definition


def materialise(root: Path) -> tuple[Path, CaseRecord]:
    snap = root / "snapshot"
    for rel, text in FILES.items():
        p = snap / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    case = CaseRecord(instance_id=CASE_ID, repo="syn/statslib", base_commit=SHA, version="1", problem_statement=ISSUE, datasets=["verified"])
    return snap, case


def is_relevant(chunk: Any) -> bool:  # noqa: ANN401
    for p, s in RELEVANT:
        if chunk.path == p and (s is None or (chunk.symbol or "").split(".")[-1] == s):
            return True
    return False


def stamp() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
