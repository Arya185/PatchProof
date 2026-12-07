"""Scripted HTTP transport (NEVER a provider). Records every call that reaches it so tests can assert that blocked requests were not dispatched."""

from __future__ import annotations

import hashlib
import json
import threading
from typing import Any

import requests

GEN, EMB, RER = "scripted-gen", "BAAI/bge-m3", "Qwen/Qwen3-Reranker-0.6B"


class Resp:
    def __init__(self, status: int, body: Any, headers: dict[str, str] | None = None) -> None:
        self.status_code, self._b, self.headers = status, body, headers or {}

    def json(self) -> Any:
        if self._b is None:
            raise ValueError("no json")
        return self._b


class ScriptedHTTP:
    def __init__(self, chat_handler: Any = None, credits: float | None = 1.0, usage: bool = True) -> None:
        self.calls: list[tuple[str, str]] = []
        self.queue: list[Any] = []  # statuses / exceptions returned before normal handling
        self.chat_handler, self.credits, self.usage = chat_handler or (lambda messages: "{}"), credits, usage
        self.mu = threading.Lock()
        self.bodies: list[Any] = []

    def count(self, prefix: str = "") -> int:
        return sum(1 for _, p in self.calls if p.startswith(prefix))

    def request(self, method: str, url: str, **kw: Any) -> Resp:
        path = "/" + url.split("//", 1)[1].split("/", 1)[1]
        with self.mu:
            self.calls.append((method, path))
            self.bodies.append(kw.get("json"))
            nxt = self.queue.pop(0) if self.queue else None
        if isinstance(nxt, BaseException):
            raise nxt
        if isinstance(nxt, tuple):
            return Resp(nxt[0], {"detail": {"code": "scripted"}}, nxt[1])
        body = kw.get("json")
        if path.startswith("/v1/models"):
            return Resp(200, {"models": [{"name": EMB, "inputs": ["text"], "outputs": ["dense"], "revision": "s"}, {"name": RER, "inputs": ["text"], "outputs": ["score"], "revision": "s"},
                                         {"name": GEN, "inputs": ["text"], "outputs": ["tokens"], "capabilities": {}}]})  # fmt: skip
        if path.startswith("/v1/encode"):
            vecs = []
            for it in body["items"]:
                v = [0.0] * 1024
                for w in set(it["text"].lower().split()):
                    v[int(hashlib.sha256(w.encode()).hexdigest(), 16) % 1024] += 1.0
                n = sum(x * x for x in v) ** 0.5 or 1.0
                vecs.append({"dense": {"values": [x / n for x in v], "dims": 1024}})
            return Resp(200, {"model": EMB, "items": vecs})
        if path.startswith("/v1/score"):
            q = set(body["query"]["text"].lower().split())
            sc = [{"item_id": it["id"], "score": len(q & set(it["text"].lower().split())) / (len(q) or 1)} for it in body["items"]]
            return Resp(200, {"model": RER, "scores": sc})
        if path.startswith("/v1/chat/completions"):
            content = self.chat_handler(body["messages"])
            content = getattr(content, "content", content)
            usage: dict[str, Any] = {"prompt_tokens": len(json.dumps(body)) // 4, "completion_tokens": max(1, len(content) // 4)}
            if self.credits is not None:
                usage["credits_charged"] = self.credits
            return Resp(200, {"model": GEN, "choices": [{"message": {"content": content}, "finish_reason": "stop"}], **({"usage": usage} if self.usage else {})})
        return Resp(404, {})


def real_session_type() -> type:
    return requests.Session
