"""Test-side wrapper: environment problems are reported as BLOCKED (skipped), never as success."""

from patchproof.verification.synthetic import *  # noqa: F401,F403,I001
from patchproof.verification.synthetic import SyntheticUnavailable
from patchproof.verification.synthetic import make_env as _make_env
from tests.conftest import blocked


def make_env(*args, **kwargs):  # noqa: ANN002, ANN003, ANN201
    try:
        return _make_env(*args, **kwargs)
    except SyntheticUnavailable as exc:
        blocked(str(exc))
