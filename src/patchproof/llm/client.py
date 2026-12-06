"""OpenAI-compatible chat-completions client (SIE Serverless `POST /v1/chat/completions`).

Reuses the SIE transport (bounded retry, 401/403 fail-fast, 429/503 back-off, redaction). Model
capability is checked against live discovery: the model must emit `tokens` (generation), so an
embedding/reranking model is rejected with an explicit unsupported-capability error.
No fallback provider exists.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from patchproof.errors import PatchProofError, SIEError
from patchproof.sie.client import CallMeta, SIEClient


class LLMError(PatchProofError):
    code = "LLM_ERROR"

    def __init__(self, message: str, *, kind: str, request_id: str | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.request_id = request_id


@dataclass(frozen=True)
class ChatResult:
    content: str
    finish_reason: str
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None
    reasoning_tokens: int | None
    credits_charged: float | None  # provider-reported credits; NOT converted to money
    meta: CallMeta


class LLMClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout_s: float = 240.0,
        max_retries: int = 100,
        retry_deadline_s: float = 600.0,
        max_tokens: int = 8192,
        temperature: float = 0.0,
        reasoning_effort: str | None = None,
        check_capability: bool = True,
        session: Any = None,
        sleep: Any = None,
    ) -> None:
        kw: dict[str, Any] = {}
        if session is not None:
            kw["session"] = session
        if sleep is not None:
            kw["sleep"] = sleep
        self._t = SIEClient(
            api_key=api_key,
            base_url=base_url,
            timeout_s=timeout_s,
            max_retries=max_retries,
            generation_policy=True,
            deadline_s=retry_deadline_s,
            max_retry_after_s=120.0,
            **kw,
        )
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.reasoning_effort = reasoning_effort
        self.check_capability = check_capability
        self._checked = False

    def __repr__(self) -> str:
        return (
            f"LLMClient(model={self.model!r}, base_url={self._t.base_url!r}, api_key='[REDACTED]')"
        )

    @property
    def is_real_transport(self) -> bool:
        return self._t.is_real_transport

    def capabilities(self) -> dict[str, Any]:
        for m in self._t.list_models():
            if m.name == self.model:
                extra = m.model_extra or {}
                return {"outputs": m.outputs, "capabilities": extra.get("capabilities") or {}}
        raise LLMError(f"model {self.model!r} not in discovery listing", kind="model_unavailable")

    def _ensure_capability(self) -> None:
        if self._checked or not self.check_capability:
            return
        try:
            info = self.capabilities()
        except SIEError as exc:
            raise LLMError(str(exc), kind=exc.kind, request_id=exc.request_id) from None
        if "tokens" not in info["outputs"]:
            raise LLMError(
                f"model {self.model!r} does not support generation (outputs={info['outputs']})",
                kind="unsupported_capability",
            )
        reasoning = (info["capabilities"] or {}).get("reasoning") or {}
        efforts = reasoning.get("effort") or []
        if self.reasoning_effort and self.reasoning_effort not in efforts:
            # Models without a reasoning-effort control reject the field with 400; drop it.
            self.reasoning_effort = None
        self._checked = True

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> ChatResult:
        self._ensure_capability()
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens or self.max_tokens,
            "temperature": self.temperature if temperature is None else temperature,
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        try:
            data, meta = self._t._request("POST", "/v1/chat/completions", body)
        except SIEError as exc:
            if exc.kind == "http_error" and exc.status == 400 and "unsupported" in str(exc).lower():
                raise LLMError(
                    str(exc), kind="unsupported_capability", request_id=exc.request_id
                ) from None
            raise
        return self._parse(data, meta)

    def _parse(self, data: Any, meta: CallMeta) -> ChatResult:
        def bad(msg: str) -> LLMError:
            return LLMError(msg, kind="malformed_response", request_id=meta.request_id)

        if (
            not isinstance(data, dict)
            or not isinstance(data.get("choices"), list)
            or not data["choices"]
        ):
            raise bad("chat response missing 'choices'")
        choice = data["choices"][0]
        msg = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(msg, dict):
            raise bad("choice missing 'message'")
        content = msg.get("content")
        if content is None:
            content = ""
        if not isinstance(content, str):
            raise bad("message content is not a string")
        finish = choice.get("finish_reason")
        if not isinstance(finish, str):
            raise bad("finish_reason missing")
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}

        def num(v: Any) -> int | None:
            return int(v) if isinstance(v, int | float) and not isinstance(v, bool) else None

        credits = usage.get("credits_charged")
        details = usage.get("completion_tokens_details")
        return ChatResult(
            content=content,
            finish_reason=finish,
            model=str(data.get("model", self.model)),
            prompt_tokens=num(usage.get("prompt_tokens")),
            completion_tokens=num(usage.get("completion_tokens")),
            reasoning_tokens=num(details.get("reasoning_tokens"))
            if isinstance(details, dict)
            else None,
            credits_charged=float(credits)
            if isinstance(credits, int | float) and math.isfinite(credits)
            else None,
            meta=meta,
        )


def llm_from_settings(settings: Any) -> LLMClient:
    key, base, model = settings.llm_endpoint()
    return LLMClient(
        api_key=key,
        base_url=base,
        model=model,
        timeout_s=settings.llm_timeout_s,
        retry_deadline_s=settings.llm_retry_deadline_s,
        max_tokens=settings.llm_max_tokens,
        temperature=settings.llm_temperature,
        reasoning_effort=settings.llm_reasoning_effort,
        # Capability discovery is SIE-specific; generic providers skip it.
        check_capability=settings.llm_provider == "sie",
    )
