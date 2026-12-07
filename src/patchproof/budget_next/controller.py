"""One authoritative, thread-safe budget controller per job. Every provider HTTP attempt (generation, embedding, reranking, metadata, retries) is authorised HERE
before it is dispatched. Counters never reset (no revision, role or retry resets them). Credits are a SOFT target: reported usage only, never a financial cap."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from patchproof.errors import SIEError

LEDGER_MAX = 600


@dataclass(frozen=True)
class Limits:
    candidates: int = 3
    revisions: int = 2
    verifier_requests: int = 2
    logical_generation: int = 20
    http_attempts: int = 60
    input_tokens: int = 100_000
    output_tokens: int = 12_000
    wall_s: float = 600.0
    job_retries: int = 0
    credit_soft_target: float = 15_000.0
    max_retries_per_request: int = 2
    min_output_reserve: int = 64
    input_overhead_tokens: int = 512  # per generation attempt, on top of the serialized-body byte bound
    embed_max_items: int = 32
    embed_max_chars_item: int = 4_000
    embed_max_chars_request: int = 140_000
    embed_cum_chars: int = 1_500_000
    rerank_max_docs: int = 64
    rerank_max_chars_doc: int = 1_600
    rerank_max_chars_request: int = 150_000
    rerank_cum_chars: int = 600_000


class BudgetBlocked(SIEError):
    """Raised BEFORE dispatch. kind='budget' so existing runtimes classify it as BUDGET_EXHAUSTED."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"budget gate blocked the request: {reason}", kind="budget")
        self.reason = reason


@dataclass
class Attempt:
    attempt_id: int
    kind: str
    role: str
    logical_id: int
    reserve_in: int = 0
    reserve_out: int = 0
    body: Any = None
    timeout: float | None = None
    status: str = "authorized"


@dataclass
class State:
    http: int = 0
    logical_gen: int = 0
    role_gen: dict[str, int] = field(default_factory=dict)
    logical_by_kind: dict[str, int] = field(default_factory=lambda: {"generation": 0, "embedding": 0, "rerank": 0, "metadata": 0})
    http_by_kind: dict[str, int] = field(default_factory=lambda: {"generation": 0, "embedding": 0, "rerank": 0, "metadata": 0})
    in_committed: int = 0
    out_committed: int = 0
    in_reserved_open: int = 0
    out_reserved_open: int = 0
    embed_chars: int = 0
    embed_items: int = 0
    rerank_chars: int = 0
    credits_reported: float = 0.0
    credits_unknown_calls: int = 0
    credits_known_calls: int = 0
    uncertain: int = 0
    discrepancies: int = 0
    halted: str | None = None
    cancelled: bool = False
    blocked: int = 0


class BudgetController:
    def __init__(self, limits: Limits | None = None, *, job_dir: Path | None = None, clock: Any = time.monotonic) -> None:
        self.limits, self.s = limits or Limits(), State()
        self._mu, self._clock, self._t0 = threading.RLock(), clock, clock()
        self._n, self._lid = 0, 0
        self.ledger: list[dict[str, Any]] = []
        self.job_dir = Path(job_dir) if job_dir else None
        self.guarded_sessions: set[int] = set()  # ids of sessions this controller guards (unguarded transports are rejected)

    # ---- helpers
    def remaining_s(self) -> float:
        return self.limits.wall_s - (self._clock() - self._t0)

    def _rec(self, a: Attempt | None, status: str, **extra: Any) -> None:
        row = {"t": round(self._clock() - self._t0, 3), "attempt": a.attempt_id if a else None, "role": a.role if a else extra.pop("role", None), "kind": a.kind if a else extra.pop("kind", None), "logical": a.logical_id if a else None,
               "status": status, "reserved_input": a.reserve_in if a else None, "reserved_output": a.reserve_out if a else None, "http_attempts_used": self.s.http, "remaining": self.remaining(), **extra}  # fmt: skip
        self.ledger.append(row)
        if len(self.ledger) > LEDGER_MAX:
            del self.ledger[: len(self.ledger) - LEDGER_MAX]
        self._persist()

    def remaining(self) -> dict[str, Any]:
        s, lim = self.s, self.limits
        return {"http_attempts": lim.http_attempts - s.http, "logical_generation": lim.logical_generation - s.logical_gen, "input_tokens": lim.input_tokens - s.in_committed - s.in_reserved_open,
                "output_tokens": lim.output_tokens - s.out_committed - s.out_reserved_open, "wall_s": round(self.remaining_s(), 1)}  # fmt: skip

    def snapshot(self) -> dict[str, Any]:
        s = self.s
        return {"limits": asdict(self.limits), "http_attempts": s.http, "http_by_kind": dict(s.http_by_kind), "logical_by_kind": dict(s.logical_by_kind), "logical_generation": s.logical_gen, "role_generation": dict(s.role_gen), "input_tokens_committed": s.in_committed,
                "output_tokens_committed": s.out_committed, "embed_chars": s.embed_chars, "embed_items": s.embed_items, "rerank_chars": s.rerank_chars, "credits_reported": s.credits_reported if s.credits_known_calls else None,
                "credits_known_calls": s.credits_known_calls, "credits_unknown_calls": s.credits_unknown_calls, "uncertain_requests": s.uncertain, "usage_discrepancies": s.discrepancies, "halted": s.halted, "cancelled": s.cancelled, "blocked_requests": s.blocked,
                "remaining": self.remaining(), "credit_note": "soft target on provider-reported credits only; an in-flight request may exceed it; not a financial cap"}  # fmt: skip

    def _persist(self) -> None:
        if not self.job_dir:
            return
        d = self.job_dir / "report"
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "budget_ledger.json.tmp"
        tmp.write_text(json.dumps({"summary": self.snapshot(), "ledger": self.ledger}, default=str))
        tmp.replace(d / "budget_ledger.json")

    def _block(self, reason: str, **extra: Any) -> None:
        self.s.blocked += 1
        self._rec(None, "blocked", reason=reason, **extra)
        raise BudgetBlocked(reason)

    def cancel(self) -> None:
        with self._mu:
            self.s.cancelled = True
            self._rec(None, "cancelled", kind="control", role="control")

    def halt(self, reason: str) -> None:
        with self._mu:
            self.s.halted = reason
            self._rec(None, "halted", reason=reason, kind="control", role="control")

    # ---- logical requests (one SIEClient._request call)
    def begin_logical(self, kind: str, role: str) -> int:
        with self._mu:
            self._gate_common(kind, role)
            if kind == "generation":
                if self.s.logical_gen >= self.limits.logical_generation:
                    self._block("logical_generation_limit", role=role, kind=kind)
                if role == "verifier" and self.s.role_gen.get("verifier", 0) >= self.limits.verifier_requests:
                    self._block("verifier_request_limit", role=role, kind=kind)
                self.s.logical_gen += 1
                self.s.role_gen[role] = self.s.role_gen.get(role, 0) + 1
            self.s.logical_by_kind[kind] += 1
            self._lid += 1
            return self._lid

    def _gate_common(self, kind: str, role: str) -> None:
        if self.s.cancelled:
            self._block("cancelled", role=role, kind=kind)
        if self.s.halted:
            self._block(f"halted:{self.s.halted}", role=role, kind=kind)
        if self.remaining_s() <= 0:
            self._block("deadline_exhausted", role=role, kind=kind)
        if self.s.credits_known_calls and self.s.credits_reported >= self.limits.credit_soft_target:
            self._block("credit_soft_target_reached", role=role, kind=kind)

    # ---- one HTTP attempt
    def authorize(self, kind: str, role: str, logical_id: int, body: Any, timeout: float | None) -> Attempt:
        lim = self.limits
        with self._mu:
            self._gate_common(kind, role)
            if self.s.http >= lim.http_attempts:
                self._block("http_attempt_limit", role=role, kind=kind)
            a = Attempt(self._n + 1, kind, role, logical_id, body=body)
            rin = rout = 0
            if kind == "generation":
                if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
                    self._block("malformed_generation_body", role=role, kind=kind)
                rin = len(json.dumps(body, ensure_ascii=False).encode("utf-8")) + lim.input_overhead_tokens  # conservative: one token covers >= 1 byte
                if self.s.in_committed + self.s.in_reserved_open + rin > lim.input_tokens:
                    self._block("input_token_budget", role=role, kind=kind, would_reserve=rin)
                free = lim.output_tokens - self.s.out_committed - self.s.out_reserved_open
                if free < lim.min_output_reserve:
                    self._block("output_token_budget", role=role, kind=kind)
                req = int(body.get("max_tokens") or free)
                rout = max(lim.min_output_reserve, min(req, free))
                body = {**body, "max_tokens": rout}
                a.body = body
            elif kind == "embedding":
                items = (body or {}).get("items") if isinstance(body, dict) else None
                if not isinstance(items, list) or not items or len(items) > lim.embed_max_items:
                    self._block("embedding_batch_limit", role=role, kind=kind)
                chars = [len(str(i.get("text", ""))) for i in items]
                if max(chars) > lim.embed_max_chars_item or sum(chars) > lim.embed_max_chars_request:
                    self._block("embedding_payload_limit", role=role, kind=kind)
                if self.s.embed_chars + sum(chars) > lim.embed_cum_chars:
                    self._block("embedding_cumulative_limit", role=role, kind=kind)
                self.s.embed_chars += sum(chars)
                self.s.embed_items += len(items)
            elif kind == "rerank":
                items = (body or {}).get("items") if isinstance(body, dict) else None
                q = len(str(((body or {}).get("query") or {}).get("text", ""))) if isinstance(body, dict) else 0
                if not isinstance(items, list) or not items or len(items) > lim.rerank_max_docs:
                    self._block("rerank_doc_limit", role=role, kind=kind)
                chars = [len(str(i.get("text", ""))) for i in items]
                if max(chars) > lim.rerank_max_chars_doc or sum(chars) + q > lim.rerank_max_chars_request or q > lim.embed_max_chars_item:
                    self._block("rerank_payload_limit", role=role, kind=kind)
                if self.s.rerank_chars + sum(chars) + q > lim.rerank_cum_chars:
                    self._block("rerank_cumulative_limit", role=role, kind=kind)
                self.s.rerank_chars += sum(chars) + q
            a.reserve_in, a.reserve_out = rin, rout
            rem = self.remaining_s()
            a.timeout = min(float(timeout), rem) if timeout else rem
            self._n += 1
            self.s.http += 1
            self.s.http_by_kind[kind] += 1
            self.s.in_reserved_open += rin
            self.s.out_reserved_open += rout
            a.status = "dispatched"
            self._rec(a, "dispatched")
            return a

    def complete(self, a: Attempt, status: int | None, data: Any, error: str | None = None) -> None:
        with self._mu:
            s = self.s
            s.in_reserved_open -= a.reserve_in
            s.out_reserved_open -= a.reserve_out
            ok = error is None and status is not None and 200 <= status < 300 and isinstance(data, dict)
            usage = data.get("usage") if ok and isinstance(data.get("usage"), dict) else None
            if a.kind == "generation":
                pt = usage.get("prompt_tokens") if usage else None
                ct = usage.get("completion_tokens") if usage else None
                if ok and isinstance(pt, int) and isinstance(ct, int):
                    if pt > a.reserve_in or ct > a.reserve_out:
                        s.discrepancies += 1
                        s.in_committed += max(pt, 0)
                        s.out_committed += max(ct, 0)
                        self.s.halted = "usage_exceeded_reservation"
                    else:
                        s.in_committed += pt
                        s.out_committed += ct
                else:  # usage missing or request failed after dispatch: the reservation is retained (possibly billed)
                    s.in_committed += a.reserve_in
                    s.out_committed += a.reserve_out
                    s.uncertain += 1
            cr = usage.get("credits_charged") if usage else None
            if isinstance(cr, int | float) and not isinstance(cr, bool) and cr >= 0:
                s.credits_reported += float(cr)
                s.credits_known_calls += 1
            else:
                s.credits_unknown_calls += 1
            a.status = "completed" if ok else "failed"
            self._rec(a, a.status, http_status=status, error=error, actual_input=(usage or {}).get("prompt_tokens"), actual_output=(usage or {}).get("completion_tokens"), credits=cr if cr is not None else "unknown")
