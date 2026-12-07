"""Product repair-agent adapter (subclass of the unmodified RepairAgent).

Extension points used (verified in agent/controller.py): `_prompt(allowed)` (message construction) and `_generate(allowed)`
(one validated model turn; `allowed` is both advertised and enforced). Validation, state restrictions and the invalid-action
limit stay in the parent. This adapter only (1) states the schema's real constraints, (2) optionally removes inspect_batch,
(3) turns a parser error into actionable feedback, and (4) records sanitized diagnostics. It never rewrites or executes an
invalid action.
"""

from __future__ import annotations

import json
from typing import Any, get_args

from pydantic import BaseModel

from patchproof.agent.actions import (
    Action,
    SubRead,
    SubSearch,
    SubSymbol,
    parse_action,
)
from patchproof.agent.controller import SYSTEM_PROMPT, RepairAgent
from patchproof.product.diagnostics import DiagnosticsLog, digest

AGENT_PROMPT_VERSION = "product-agent-prompt-1"
BATCH_LINE_PREFIX = '{"action":"inspect_batch"'


def _models() -> dict[str, type[BaseModel]]:
    out: dict[str, type[BaseModel]] = {}
    for annotated in get_args(Action):  # Annotated[Union[...], Field(discriminator)]
        for m in get_args(annotated) or (annotated,):
            if isinstance(m, type) and issubclass(m, BaseModel) and "action" in m.model_fields:
                out[get_args(m.model_fields["action"].annotation)[0]] = m
    return out


def nested_batch_actions() -> list[str]:
    """Tags accepted inside inspect_batch.requests, derived from the real schema."""
    return sorted(get_args(m.model_fields["action"].annotation)[0] for m in (SubRead, SubSearch, SubSymbol))


def _shape(model: type[BaseModel]) -> str:
    parts = []
    for name, f in model.model_fields.items():
        if name in ("thought",):
            continue
        parts.append(f'"{name}"' + ("" if f.is_required() else "?"))
    return ",".join(parts)


def capability_text(allowed: frozenset[str], mode: str) -> str:
    models = _models()
    lines = ["## Action capabilities (derived from the controller's schema; '?' = optional field)"]
    for a in sorted(allowed):
        if a in models:
            lines.append(f"- {a}: {{{_shape(models[a])}}}")
    nested = nested_batch_actions()
    if "inspect_batch" in allowed and mode == "batch":
        lines.append(f"- inspect_batch accepts ONLY these nested operations: {', '.join(nested)}. Any other nested action makes the whole reply invalid.")
        standalone_only = sorted(a for a in allowed if a in {"list_files", "retrieve_evidence", "inspect_diff"})
        if standalone_only:
            lines.append(f"- These must be sent as separate standalone actions, never inside inspect_batch: {', '.join(standalone_only)}.")
        lines.append('- Valid batch: {"action":"inspect_batch","requests":[{"action":"read_file","path":"pkg/mod.py","start":1,"end":80},{"action":"search","pattern":"def name"}]}')
    elif mode == "single":
        lines.append("- Send exactly one action per reply (inspect_batch is not available).")
    if "list_files" in allowed:
        lines.append('- Valid standalone: {"action":"list_files","path":"pkg"}')
    return "\n".join(lines)


def product_system_prompt(mode: str) -> str:
    out = []
    for ln in SYSTEM_PROMPT.splitlines():
        if ln.startswith(BATCH_LINE_PREFIX):
            if mode == "single":
                continue
            ln = f'{BATCH_LINE_PREFIX},"requests":[<1-4 items, each ONLY read_file | search | symbol_lookup>]}}   (list_files, retrieve_evidence and every other action are NOT allowed inside a batch)'
        out.append(ln)
    return "\n".join(out)


def explain_invalid(reply: str, allowed: frozenset[str], mode: str) -> tuple[str, str]:
    """-> (feedback_text, category). Built only from the schema and the CURRENT allowed set; grants nothing."""
    nested = nested_batch_actions()
    try:
        obj = json.loads(reply[reply.index("{") :]) if "{" in reply else None
    except ValueError:
        obj = None
    if isinstance(obj, dict) and obj.get("action") == "inspect_batch" and isinstance(obj.get("requests"), list):
        bad = sorted({str(r.get("action")) for r in obj["requests"] if isinstance(r, dict) and r.get("action") not in nested})
        if bad:
            alt = [b for b in bad if b in allowed]
            msg = f"INVALID_ACTION: {', '.join(bad)} is not permitted inside inspect_batch. Permitted nested operations: {', '.join(nested)}."
            if alt:
                msg += f" To use {', '.join(alt)}, submit it as a separate standalone action."
            msg += f" Allowed actions now: {', '.join(sorted(allowed))}. Resend one corrected JSON object."
            return msg, "NESTED_ACTION_NOT_PERMITTED"
    if isinstance(obj, dict) and obj.get("action") and obj.get("action") not in allowed:
        return f"INVALID_ACTION: {obj.get('action')!r} is not allowed now. Allowed actions now: {', '.join(sorted(allowed))}.", "ACTION_NOT_ALLOWED_NOW"
    return f"INVALID_ACTION: the reply did not match the schema. Allowed actions now: {', '.join(sorted(allowed))}. Reply with exactly one JSON object.", "SCHEMA_VIOLATION"


def _raw_shape(reply: str) -> dict[str, Any]:
    try:
        obj = json.loads(reply[reply.index("{") :])
    except ValueError:
        return {"action": None, "nested": None}
    if not isinstance(obj, dict):
        return {"action": None, "nested": None}
    reqs = obj.get("requests")
    nested = [str(r.get("action"))[:40] for r in reqs if isinstance(r, dict)][:8] if isinstance(reqs, list) else None
    return {"action": str(obj.get("action"))[:40], "nested": nested}


class ProductRepairAgent(RepairAgent):
    def __init__(self, *args: Any, mode_actions: str = "batch", diag: DiagnosticsLog | None = None, **kw: Any) -> None:
        super().__init__(*args, **kw)
        if mode_actions not in ("batch", "single"):
            raise ValueError("mode_actions must be 'batch' or 'single'")
        self.action_mode, self.diag = mode_actions, diag
        self._tools_before = 0

    def _effective(self, allowed: frozenset[str]) -> frozenset[str]:
        return allowed - {"inspect_batch"} if self.action_mode == "single" else allowed

    def _prompt(self, allowed: frozenset[str]) -> list[dict[str, str]]:
        eff = self._effective(allowed)
        msgs = super()._prompt(eff)
        msgs[0] = {"role": "system", "content": product_system_prompt(self.action_mode)}
        msgs[1] = {"role": "user", "content": msgs[1]["content"] + "\n\n" + capability_text(eff, self.action_mode)}
        return msgs

    def _generate(self, allowed: frozenset[str]):  # noqa: ANN202
        eff = self._effective(allowed)
        invalid_before = self.m.invalid_actions
        action = super()._generate(eff)  # parent enforces: parse -> schema -> allowed-set; limits unchanged
        rec: dict[str, Any] = {"state": self.state.value, "allowed": sorted(eff), "mode": self.action_mode, "request_no": self.m.llm_requests,
                               "capabilities_prompt": digest(capability_text(eff, self.action_mode))}  # fmt: skip
        reply = ""
        try:
            lines = (self.store.dir / "transcript.jsonl").read_text().splitlines()
            reply = json.loads(lines[-1])["reply"] if lines else ""
        except (OSError, ValueError, KeyError):
            pass
        rec["reply"] = digest(reply)
        try:
            parsed = parse_action(reply)
            rec["proposed"] = parsed.action
            rec["nested"] = [r.action for r in getattr(parsed, "requests", [])] or None
            rec["validation"] = "ACCEPTED" if action is not None else "REJECTED"
        except Exception as exc:  # noqa: BLE001
            rec["validation"] = "REJECTED"
            rec["reason"] = type(exc).__name__
            raw = _raw_shape(reply)  # what the model PROPOSED (types only), recorded even though it was rejected
            rec["proposed"], rec["nested"] = raw["action"], raw["nested"]
        if action is None and self.feedback and (self.m.invalid_actions > invalid_before or self.feedback.startswith("REJECTED")):
            text, cat = explain_invalid(reply, eff, self.action_mode)
            self.feedback = text  # replaces the raw parser text; same rejection, clearer message, no new permissions
            rec["feedback_category"] = cat
        rec["tool_calls_executed"] = self.m.tool_calls
        rec["invalid_actions_total"] = self.m.invalid_actions
        if self.diag:
            self.diag.add(**rec)
        return action
