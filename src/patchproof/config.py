"""Typed configuration. Secrets are SecretStr, registered for redaction, and never printed."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from patchproof.errors import ConfigError
from patchproof.redact import redact, register_secret

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """All configuration comes from the environment or a local, git-ignored `.env`."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    sie_api_key: SecretStr | None = Field(default=None, validation_alias="SIE_API_KEY")
    sie_base_url: str = Field(
        default="https://api.superlinked.com", validation_alias="SIE_BASE_URL"
    )
    # Defaults are the model IDs used in the official SIE docs; they are validated against
    # live model discovery (capabilities) before use and are NOT assumed to be available.
    sie_embed_model: str = Field(default="BAAI/bge-m3", validation_alias="SIE_EMBED_MODEL")
    sie_rerank_model: str = Field(
        default="BAAI/bge-reranker-v2-m3", validation_alias="SIE_RERANK_MODEL"
    )
    sie_timeout_s: float = Field(default=60.0, gt=0, le=600, validation_alias="SIE_TIMEOUT_S")
    sie_max_retries: int = Field(default=3, ge=0, le=8, validation_alias="SIE_MAX_RETRIES")

    llm_api_key: SecretStr | None = Field(default=None, validation_alias="LLM_API_KEY")
    llm_base_url: str | None = Field(default=None, validation_alias="LLM_BASE_URL")
    llm_model: str | None = Field(default=None, validation_alias="LLM_MODEL")

    evaluator_dir: Path = Field(
        default=PROJECT_ROOT.parent / "PatchProof-Evaluator" / "evaluator_private",
        validation_alias="PATCHPROOF_EVALUATOR_DIR",
    )
    workspace_dir: Path = Field(
        default=PROJECT_ROOT / "workspaces", validation_alias="PATCHPROOF_WORKSPACE_DIR"
    )
    trusted_dir: Path = Field(
        default=PROJECT_ROOT / "trusted", validation_alias="PATCHPROOF_TRUSTED_DIR"
    )
    audit_dir: Path = Field(default=PROJECT_ROOT / "audit", validation_alias="PATCHPROOF_AUDIT_DIR")
    max_repair_attempts: int = Field(default=3, ge=1, le=20, validation_alias="MAX_REPAIR_ATTEMPTS")
    exec_timeout_s: int = Field(default=300, ge=1, le=3600, validation_alias="EXEC_TIMEOUT_S")
    require_human_approval: bool = Field(default=True, validation_alias="REQUIRE_HUMAN_APPROVAL")
    sandbox_image: str = Field(default="patchproof-sandbox:py39", validation_alias="SANDBOX_IMAGE")
    swebench_dataset: str = Field(
        default="SWE-bench/SWE-bench_Verified", validation_alias="SWEBENCH_DATASET"
    )
    swebench_namespace: str = Field(default="", validation_alias="SWEBENCH_NAMESPACE")
    swebench_pinned_version: str = "3.0.17"

    def model_post_init(self, __context: Any) -> None:
        for secret in (self.sie_api_key, self.llm_api_key):
            if secret is not None:
                register_secret(secret.get_secret_value())

    @field_validator("sie_base_url")
    @classmethod
    def _https(cls, v: str) -> str:
        v = v.rstrip("/")
        if not v.startswith("https://") and not v.startswith("http://localhost"):
            raise ValueError("SIE_BASE_URL must use https")
        return v

    @model_validator(mode="after")
    def _separation(self) -> Settings:
        ev = self.evaluator_dir.expanduser().resolve()
        for name, other in (("workspace_dir", self.workspace_dir), ("audit_dir", self.audit_dir)):
            o = other.expanduser().resolve()
            if ev == o or ev in o.parents or o in ev.parents:
                raise ValueError(f"{name} must not overlap the private evaluator directory")
        return self

    # --- requirement checks -------------------------------------------------
    def require_sie(self) -> SecretStr:
        if self.sie_api_key is None or not self.sie_api_key.get_secret_value().strip():
            raise ConfigError("SIE_API_KEY is not set (put it in the environment or a local .env)")
        return self.sie_api_key

    def require_llm(self) -> SecretStr:
        missing = [
            n
            for n, v in (
                ("LLM_API_KEY", self.llm_api_key),
                ("LLM_BASE_URL", self.llm_base_url),
                ("LLM_MODEL", self.llm_model),
            )
            if not v
        ]
        if missing:
            raise ConfigError("Missing LLM configuration: " + ", ".join(missing))
        assert self.llm_api_key is not None
        return self.llm_api_key

    def safe_summary(self) -> dict[str, Any]:
        """Representation safe for logs and reports: secrets reduced to set/unset."""
        return {
            "sie_api_key": "set" if self.sie_api_key else "unset",
            "sie_base_url": self.sie_base_url,
            "sie_embed_model": self.sie_embed_model,
            "sie_rerank_model": self.sie_rerank_model,
            "llm_api_key": "set" if self.llm_api_key else "unset",
            "llm_base_url": self.llm_base_url,
            "llm_model": self.llm_model,
            "evaluator_dir": str(self.evaluator_dir),
            "workspace_dir": str(self.workspace_dir),
            "max_repair_attempts": self.max_repair_attempts,
            "exec_timeout_s": self.exec_timeout_s,
            "require_human_approval": self.require_human_approval,
            "sandbox_image": self.sandbox_image,
        }

    def __repr__(self) -> str:
        return redact(f"Settings({self.safe_summary()})")

    __str__ = __repr__


def load_settings(**overrides: Any) -> Settings:
    try:
        return Settings(**overrides)
    except ValueError as exc:
        raise ConfigError(f"Invalid configuration: {exc}") from None
