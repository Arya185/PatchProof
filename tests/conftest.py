from __future__ import annotations

import pytest

from patchproof.redact import clear_registered_secrets


@pytest.fixture(autouse=True)
def _clean_secrets():
    clear_registered_secrets()
    yield
    clear_registered_secrets()


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    for k in ("SIE_API_KEY", "SIE_BASE_URL", "LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)


def blocked(reason: str):
    """Report an environment blocker. Pytest shows this as SKIPPED with a BLOCKED prefix;
    a skipped integration test is NEVER evidence of a successful integration."""
    pytest.skip(f"BLOCKED: {reason}")
