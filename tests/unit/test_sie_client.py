"""Unit tests for the SIE client.

EVERYTHING here uses a MOCK transport (`FakeSession`). These tests prove parsing, retry and
error handling only. They are NOT evidence of a live SIE integration (see tests/integration).
"""

import pytest
import requests

from patchproof.errors import SIEAccessError, SIEAuthError, SIEError
from patchproof.sie.client import SIEClient

KEY = "sk-sie-UNITTESTKEY123456"
MODELS = {
    "models": [
        {"name": "emb", "inputs": ["text"], "outputs": ["dense"], "dims": {"dense": 3}},
        {"name": "rr", "inputs": ["text"], "outputs": ["score"], "dims": {}},
        {"name": "img", "inputs": ["image"], "outputs": ["dense"], "dims": {}},
    ]
}


class FakeResp:
    def __init__(self, status=200, body=None, headers=None, bad_json=False):
        self.status_code, self._body, self.headers, self._bad = (
            status,
            body,
            headers or {},
            bad_json,
        )

    def json(self):
        if self._bad:
            raise ValueError("bad json")
        return self._body


class FakeSession:  # MOCK
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, json=None, headers=None, timeout=None):
        self.calls.append((method, url, json, headers, timeout))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def client(responses, **kw):
    sleeps = []
    c = SIEClient(api_key=KEY, session=FakeSession(responses), sleep=sleeps.append, **kw)
    c.sleeps = sleeps
    return c


def emb_body(vecs):
    return {
        "model": "emb",
        "items": [{"dense": {"dims": len(v), "dtype": "float32", "values": v}} for v in vecs],
    }


def test_mock_transport_is_not_real_transport():
    assert client([]).is_real_transport is False
    assert SIEClient(api_key=KEY).is_real_transport is True


def test_repr_hides_key():
    assert KEY not in repr(client([]))


def test_401_fails_immediately_no_retry():
    c = client([FakeResp(401, {"detail": {"code": "UNAUTHORIZED"}})])
    with pytest.raises(SIEAuthError) as ei:
        c.list_models()
    assert ei.value.status == 401 and c.sleeps == [] and len(c.session.calls) == 1


def test_403_fails_immediately():
    c = client([FakeResp(403, {})])
    with pytest.raises(SIEAccessError):
        c.list_models()
    assert len(c.session.calls) == 1


def test_429_retries_respecting_retry_after_then_succeeds():
    c = client(
        [FakeResp(429, {}, {"Retry-After": "7"}), FakeResp(200, MODELS, {"X-Trace-ID": "rid-1"})]
    )
    assert len(c.list_models()) == 3
    assert len(c.session.calls) == 2 and c.sleeps[0] >= 7


def test_retry_after_is_capped():
    c = client([FakeResp(429, {}, {"Retry-After": "99999"}), FakeResp(200, MODELS)])
    c.list_models()
    assert c.sleeps[0] <= 60 + 1


def test_503_retry_bounded_then_fails():
    c = client([FakeResp(503, {})] * 10, max_retries=2)
    with pytest.raises(SIEError) as ei:
        c.list_models()
    assert ei.value.kind == "unavailable" and len(c.session.calls) == 3


def test_exponential_backoff_grows():
    c = client([FakeResp(503, {})] * 4, max_retries=3, backoff_base_s=1.0)
    with pytest.raises(SIEError):
        c.list_models()
    assert c.sleeps[0] < c.sleeps[1] < c.sleeps[2]


def test_timeout_is_retried_then_structured_error():
    c = client([requests.Timeout()] * 3, max_retries=2)
    with pytest.raises(SIEError) as ei:
        c.list_models()
    assert ei.value.kind == "timeout"


def test_invalid_json():
    with pytest.raises(SIEError) as ei:
        client([FakeResp(200, bad_json=True)]).list_models()
    assert ei.value.kind == "invalid_json"


def test_malformed_models_response():
    with pytest.raises(SIEError) as ei:
        client([FakeResp(200, {"nope": []})]).list_models()
    assert ei.value.kind == "malformed_response"


def test_400_not_retried():
    c = client([FakeResp(400, {"detail": {"code": "INVALID_INPUT"}})])
    with pytest.raises(SIEError) as ei:
        c.list_models()
    assert ei.value.kind == "http_error" and len(c.session.calls) == 1


def test_request_id_and_latency_captured():
    c = client(
        [FakeResp(200, MODELS), FakeResp(200, emb_body([[0.1, 0.2, 0.3]]), {"X-Trace-ID": "abc"})]
    )
    r = c.embed(["hello"], "emb")
    assert r.meta.request_id == "abc" and r.meta.latency_ms >= 0 and r.dims == 3
    method, url, body, headers, timeout = c.session.calls[1]
    assert (
        url.endswith("/v1/encode/emb")
        and headers["Authorization"] == f"Bearer {KEY}"
        and timeout == 60.0
    )
    assert body["items"][0]["text"] == "hello"


def test_embedding_validation_empty():
    c = client(
        [FakeResp(200, MODELS), FakeResp(200, {"items": [{"dense": {"dims": 0, "values": []}}]})]
    )
    with pytest.raises(SIEError) as ei:
        c.embed(["x"], "emb")
    assert ei.value.kind == "empty_embedding"


@pytest.mark.parametrize(
    "body",
    [
        {"items": []},
        {"items": [{"dense": {"values": [float("nan")]}}]},
        {"items": [{"dense": {"values": ["a"]}}]},
        {"items": [{"dense": {"dims": 5, "values": [0.1]}}]},
        {"items": [{"sparse": {}}]},
        {"foo": 1},
        {"items": [{"dense": {"values": [0.1]}}, {"dense": {"values": [0.1, 0.2]}}]},
    ],
)
def test_embedding_validation_malformed(body):
    c = client([FakeResp(200, MODELS), FakeResp(200, body)])
    with pytest.raises(SIEError) as ei:
        c.embed(["x", "y"] if len(body.get("items", [])) == 2 else ["x"], "emb")
    assert ei.value.kind in {"malformed_response", "empty_embedding"}


def test_embed_rejects_empty_input():
    with pytest.raises(SIEError):
        client([]).embed([""], "emb")


def test_capability_validation():
    with pytest.raises(SIEError) as ei:
        client([FakeResp(200, MODELS)]).embed(["x"], "rr")
    assert ei.value.kind == "capability_mismatch"
    with pytest.raises(SIEError) as ei:
        client([FakeResp(200, MODELS)]).embed(["x"], "img")
    assert ei.value.kind == "capability_mismatch"
    with pytest.raises(SIEError) as ei:
        client([FakeResp(200, MODELS)]).rerank("q", ["d"], "emb")
    assert ei.value.kind == "capability_mismatch"
    with pytest.raises(SIEError) as ei:
        client([FakeResp(200, MODELS)]).embed(["x"], "ghost")
    assert ei.value.kind == "model_unavailable"


def score_body(pairs):
    return {
        "model": "rr",
        "scores": [{"item_id": i, "score": s, "rank": k} for k, (i, s) in enumerate(pairs)],
    }


def test_rerank_maps_indices_and_orders():
    c = client(
        [FakeResp(200, MODELS), FakeResp(200, score_body([("d2", 0.9), ("d0", 0.5), ("d1", 0.1)]))]
    )
    r = c.rerank("q", ["a", "b", "c"], "rr")
    assert [x.index for x in r.ranking] == [2, 0, 1] and [x.rank for x in r.ranking] == [0, 1, 2]


@pytest.mark.parametrize(
    "pairs",
    [
        [("d5", 0.9), ("d0", 0.5)],  # out of range
        [("d0", 0.9), ("d0", 0.5)],  # duplicate
        [("x", 0.9), ("d1", 0.5)],  # bad id
        [("d0", 0.9)],  # missing
        [("d0", float("inf")), ("d1", 0.1)],  # non-finite
    ],
)
def test_rerank_invalid_indices(pairs):
    c = client([FakeResp(200, MODELS), FakeResp(200, score_body(pairs))])
    with pytest.raises(SIEError) as ei:
        c.rerank("q", ["a", "b"], "rr")
    assert ei.value.kind in {"invalid_index", "malformed_response"}


def test_no_silent_fallback_provider():
    """A failing SIE call raises; nothing else is contacted."""
    c = client([FakeResp(503, {})] * 5, max_retries=1)
    with pytest.raises(SIEError):
        c.list_models()
    assert all(call[1].startswith("https://api.superlinked.com") for call in c.session.calls)
