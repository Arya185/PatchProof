"""Guarded transport: the single boundary every provider HTTP attempt crosses (SIEClient._request -> session.request). The session object stays a genuine requests.Session
(so `is_real_transport` stays truthful); only its bound `request` is replaced by the gate. No redirects, no adapter-level retries."""

from __future__ import annotations

import contextvars
from typing import Any

import requests

from patchproof.budget_next.controller import Attempt, BudgetBlocked, BudgetController
from patchproof.errors import SIEError
from patchproof.sie.client import SIEClient

ROLE: contextvars.ContextVar[str] = contextvars.ContextVar("pp_budget_role", default="unattributed")
LOGICAL: contextvars.ContextVar[int | None] = contextvars.ContextVar("pp_budget_logical", default=None)


def classify_path(path: str) -> str:
    if path.startswith("/v1/chat/completions"):
        return "generation"
    if path.startswith("/v1/encode"):
        return "embedding"
    if path.startswith("/v1/score"):
        return "rerank"
    if path.startswith("/v1/models"):
        return "metadata"
    return "unknown"


def guard_session(session: Any, ctl: BudgetController, base_url: str) -> Any:  # noqa: ANN401
    if id(session) in ctl.guarded_sessions:  # a session shared by two clients is gated exactly once (never double counted)
        return session
    orig = session.request

    def request(method: str, url: str, **kw: Any) -> Any:  # noqa: ANN401
        path = url[len(base_url):] if url.startswith(base_url) else url
        kind = classify_path(path)
        if kind == "unknown":
            raise BudgetBlocked("unknown_endpoint")
        lid = LOGICAL.get()
        if lid is None:  # a request that did not go through the guarded client entry point
            raise BudgetBlocked("unattributed_request")
        a: Attempt = ctl.authorize(kind, ROLE.get(), lid, kw.get("json"), kw.get("timeout"))
        kw["timeout"], kw["allow_redirects"] = a.timeout, False
        if kind == "generation":
            kw["json"] = a.body
        try:
            resp = orig(method, url, **kw)
        except BaseException as exc:
            ctl.complete(a, None, None, error=type(exc).__name__)
            raise
        data = None
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            data = None
        ctl.complete(a, getattr(resp, "status_code", None), data)
        return resp

    session.request = request
    ctl.guarded_sessions.add(id(session))
    return session


def guard_client(client: SIEClient, ctl: BudgetController) -> SIEClient:
    """Guards a SIEClient: bounded retries, genuine session with a gated request, clamped retry sleeps, logical-request accounting."""
    client.max_retries = min(client.max_retries, ctl.limits.max_retries_per_request)
    client.deadline_s = min(client.deadline_s or ctl.limits.wall_s, ctl.limits.wall_s)
    if isinstance(client.session, requests.Session):
        for scheme in ("http://", "https://"):
            client.session.mount(scheme, requests.adapters.HTTPAdapter(max_retries=0))  # no hidden transport-level retries
    guard_session(client.session, ctl, client.base_url)
    inner_sleep = client.sleep

    def sleep(seconds: float) -> None:
        if ctl.remaining_s() <= seconds:
            raise BudgetBlocked("deadline_before_retry_sleep")
        inner_sleep(seconds)

    client.sleep = sleep
    orig = client._request

    def _request(method: str, path: str, body: dict[str, Any] | None = None) -> Any:  # noqa: ANN401
        kind = classify_path(path)
        if kind == "unknown":
            raise BudgetBlocked("unknown_endpoint")
        lid = ctl.begin_logical(kind, ROLE.get())
        tok = LOGICAL.set(lid)
        try:
            return orig(method, path, body)
        finally:
            LOGICAL.reset(tok)

    client._request = _request
    return client


def is_guarded(client: SIEClient, ctl: BudgetController) -> bool:
    return id(client.session) in ctl.guarded_sessions and client.max_retries <= ctl.limits.max_retries_per_request


def infer_role(messages: list[dict[str, str]]) -> str:
    sys_ = (messages[0].get("content") or "") if messages else ""
    if sys_.startswith("You are the VERIFIER-side analyst"):
        return "extraction"
    if "behavioral counterexample specifications" in sys_:
        return "verifier"
    return "repair"


class GuardedLLM:
    """Delegating chat wrapper that attributes every generation to a role; refuses a raw client whose transport is not guarded by THIS controller."""

    def __init__(self, inner: Any, ctl: BudgetController, raw_client: Any = None) -> None:  # noqa: ANN401
        sie = getattr(raw_client if raw_client is not None else inner, "_t", None)
        if sie is None or not is_guarded(sie, ctl):
            raise SIEError("unguarded or unknown transport configuration rejected", kind="budget")
        self._inner, self._ctl = inner, ctl

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        return getattr(self._inner, name)

    def chat(self, messages: list[dict[str, str]], **kw: Any) -> Any:  # noqa: ANN401
        tok = ROLE.set(infer_role(messages))
        try:
            return self._inner.chat(messages, **kw)
        finally:
            ROLE.reset(tok)


class RoleScopedSIE:
    """Embedding/rerank client facade: sets role 'retrieval' for every call."""

    def __init__(self, client: SIEClient, ctl: BudgetController) -> None:
        if not is_guarded(client, ctl):
            raise SIEError("unguarded or unknown transport configuration rejected", kind="budget")
        self._c = client

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        attr = getattr(self._c, name)
        if not callable(attr):
            return attr

        def call(*a: Any, **k: Any) -> Any:  # noqa: ANN401
            tok = ROLE.set("retrieval")
            try:
                return attr(*a, **k)
            finally:
                ROLE.reset(tok)

        return call
