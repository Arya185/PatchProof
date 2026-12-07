"""Controlled product integration fixture (NOT a historical benchmark): a small dependency-free package with one defect.

The independent correctness checks live HERE, outside any repair workspace, and are never shown to the agent.
"""

from pathlib import Path

REPO_FILES = {
    "README.md": "# medianlib\n\nTiny statistics helpers.\n\n## Contract\n`median(values)` returns the median of a non-empty sequence of numbers: the middle value for an odd\nnumber of values, and the arithmetic mean of the two middle values for an even number of values.\nIt raises `ValueError` for an empty sequence.\n\nExample: `median([1, 2, 3, 4])` is `2.5`.\n",
    "medianlib/__init__.py": "from .stats import median\n\n__all__ = [\"median\"]\n",
    "medianlib/stats.py": (
        "def median(values):\n"
        "    \"\"\"Return the median of a non-empty sequence of numbers.\n\n"
        "    For an odd number of values this is the middle value of the sorted sequence.\n"
        "    For an even number of values this is the arithmetic mean of the two middle values.\n"
        "    Example: median([1, 2, 3, 4]) is 2.5.\n"
        "    Raises ValueError for an empty sequence.\n    \"\"\"\n"
        "    xs = sorted(values)\n"
        "    if not xs:\n"
        "        raise ValueError(\"median() of empty sequence\")\n"
        "    return xs[len(xs) // 2]\n"
    ),
    "tests/test_stats.py": (
        "import pytest\n\nfrom medianlib import median\n\n\n"
        "def test_odd_length():\n    assert median([3, 1, 2]) == 2\n\n\n"
        "def test_single_value():\n    assert median([7]) == 7\n\n\n"
        "def test_unsorted_input():\n    assert median([9, 1, 5, 3, 7]) == 5\n\n\n"
        "def test_empty_raises():\n    with pytest.raises(ValueError):\n        median([])\n"
    ),
}
DEFECT = "median([1, 2, 3, 4]) returns 3 but the documented median of an even-length sequence is the mean of the two middle values (2.5)."
INDEPENDENT_CHECK = """\
import sys
sys.path.insert(0, "/workspace")
from medianlib import median
assert median([1, 2, 3, 4]) == 2.5
assert median([5, 1]) == 3.0
assert median([2, 2, 4, 4]) == 3.0
assert median([1, 2, 3]) == 2
assert median([7]) == 7
try:
    median([])
except ValueError:
    pass
else:
    raise AssertionError("empty must raise")
print("INDEPENDENT_OK")
"""
GOOD_EDIT = {
    "path": "medianlib/stats.py",
    "old_text": "    return xs[len(xs) // 2]\n",
    "new_text": "    mid = len(xs) // 2\n    if len(xs) % 2:\n        return xs[mid]\n    return (xs[mid - 1] + xs[mid]) / 2\n",
}


def write_repo(root: Path) -> Path:
    for rel, text in REPO_FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root
