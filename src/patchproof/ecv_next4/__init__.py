"""ecv-next-expressibility-0.4 (Phase 9.1): soundness-preserving oracle expressibility improvements.

DEVELOPMENT-ONLY and separately versioned. It reuses the frozen ecv_next / ecv_next2 / ecv_next3 modules unchanged and is never selected implicitly:
callers must name the verifier version explicitly (`select_verifier`). It was NOT used in the Phase 8 prospective campaign; its design was informed by
the diagnostic failures observed in that campaign (20 of 20 rule-stage rejections), so any rerun on the already graded cases is exploratory.
"""

from __future__ import annotations

from typing import Any

VERSION_3 = "ecv-next-controller-0.3"  # frozen predecessor (unchanged)
VERSION_4 = "ecv-next-expressibility-0.4"  # this package


def select_verifier(version: str) -> Any:
    """Explicit version selection. There is deliberately no default: an unnamed or unknown version raises."""
    if version == VERSION_3:
        from patchproof.ecv_next3.controller3 import SuccessorController

        return SuccessorController
    if version == VERSION_4:
        from patchproof.ecv_next4.controller4 import SuccessorController4

        return SuccessorController4
    raise ValueError(f"unknown or missing verifier version {version!r}; expected one of {VERSION_3!r}, {VERSION_4!r}")
