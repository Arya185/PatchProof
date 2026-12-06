"""LIVE SIE integration tests: real HTTPS to the Superlinked Serverless API.

These never use mocks. Without SIE_API_KEY they are reported BLOCKED (skipped) and MUST NOT be
counted as a successful integration. An invalid key makes them FAIL (HTTP 401).
"""

import os

import pytest

from patchproof.config import Settings
from patchproof.errors import SIEError
from patchproof.sie.client import SIEClient
from tests.conftest import blocked

pytestmark = [pytest.mark.network, pytest.mark.live_sie, pytest.mark.integration]


@pytest.fixture(scope="module")
def live():
    settings = Settings(SIE_API_KEY=os.environ.get("SIE_API_KEY") or None)
    if settings.sie_api_key is None:
        s = Settings()  # also honour a local .env
        if s.sie_api_key is None:
            blocked("SIE_API_KEY not configured")
        settings = s
    client = SIEClient(
        api_key=settings.sie_api_key.get_secret_value(),
        base_url=settings.sie_base_url,
        timeout_s=settings.sie_timeout_s,
        max_retries=settings.sie_max_retries,
    )
    assert client.is_real_transport
    return client, settings


def test_live_model_discovery(live):
    client, _ = live
    models = client.list_models(refresh=True)
    assert models and all(m.name for m in models)


def test_live_embedding(live):
    client, settings = live
    r = client.embed(["PatchProof live embedding"], settings.sie_embed_model)
    assert r.dims > 0 and len(r.vectors) == 1 and r.meta.latency_ms > 0


def test_live_reranking(live):
    client, settings = live
    docs = ["def add(a, b): return a + b", "The weather is sunny.", "class Symbol: pass"]
    try:
        r = client.rerank("function that adds two numbers", docs, settings.sie_rerank_model)
    except SIEError as exc:
        pytest.fail(f"live rerank failed: {exc.kind}: {exc}")
    assert sorted(x.index for x in r.ranking) == [0, 1, 2]
