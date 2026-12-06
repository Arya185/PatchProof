"""Structured exception types. Messages are always passed through redaction."""

from __future__ import annotations

from patchproof.redact import redact


class PatchProofError(Exception):
    """Base error. The message is redacted at construction time."""

    code = "PATCHPROOF_ERROR"

    def __init__(self, message: str) -> None:
        super().__init__(redact(message))


class ConfigError(PatchProofError):
    code = "CONFIG_ERROR"


class RegistryError(PatchProofError):
    code = "REGISTRY_ERROR"


class PreparationError(PatchProofError):
    code = "PREPARATION_ERROR"


class PolicyViolation(PatchProofError):
    code = "POLICY_VIOLATION"

    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(f"{reason_code}: {message}")
        self.reason_code = reason_code


class ApprovalError(PatchProofError):
    code = "APPROVAL_ERROR"


class EvaluationError(PatchProofError):
    code = "EVALUATION_ERROR"


class SIEError(PatchProofError):
    """Structured SIE failure. Never carries credentials."""

    code = "SIE_ERROR"

    def __init__(
        self,
        message: str,
        *,
        kind: str,
        status: int | None = None,
        request_id: str | None = None,
        retryable: bool = False,
        attempts: int = 1,
    ) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.kind = kind
        self.status = status
        self.request_id = request_id
        self.retryable = retryable


class SIEAuthError(SIEError):
    """HTTP 401: invalid or missing API key. Never retried."""


class SIEAccessError(SIEError):
    """HTTP 403: key valid but not permitted. Never retried."""
