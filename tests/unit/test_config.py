import pytest

from patchproof.config import Settings, load_settings
from patchproof.errors import ConfigError
from patchproof.redact import REDACTED, redact

KEY = "sk-sie-SUPERSECRETVALUE123456"


def make(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_defaults_and_missing_sie_key_fails_clearly():
    s = make()
    assert s.sie_base_url == "https://api.superlinked.com"
    assert (
        s.max_repair_attempts == 5
        and s.max_generation_requests == 40
        and s.max_inspect_generations == 12
        and s.require_human_approval is True
    )
    with pytest.raises(ConfigError, match="SIE_API_KEY is not set"):
        s.require_sie()


def test_missing_llm_config_lists_names():
    with pytest.raises(ConfigError, match="LLM_API_KEY, LLM_BASE_URL, LLM_MODEL"):
        make().require_llm()


def test_env_loading(monkeypatch):
    monkeypatch.setenv("SIE_API_KEY", KEY)
    monkeypatch.setenv("MAX_REPAIR_ATTEMPTS", "5")
    monkeypatch.setenv("REQUIRE_HUMAN_APPROVAL", "false")
    s = make()
    assert s.require_sie().get_secret_value() == KEY
    assert s.max_repair_attempts == 5 and s.require_human_approval is False


def test_rejects_non_https_base_url():
    with pytest.raises(ValueError):
        make(SIE_BASE_URL="http://evil.example.com")


def test_bounds_validated():
    with pytest.raises(ValueError):
        make(MAX_REPAIR_ATTEMPTS=0)
    with pytest.raises(ValueError):
        make(EXEC_TIMEOUT_S=0)


def test_evaluator_dir_must_not_overlap_workspace(tmp_path):
    with pytest.raises(ValueError, match="overlap"):
        make(
            PATCHPROOF_EVALUATOR_DIR=tmp_path / "ev",
            PATCHPROOF_WORKSPACE_DIR=tmp_path / "ev" / "ws",
        )


def test_load_settings_wraps_errors():
    with pytest.raises(ConfigError):
        load_settings(MAX_REPAIR_ATTEMPTS=0)


def test_secret_not_in_repr_str_or_summary(monkeypatch):
    monkeypatch.setenv("SIE_API_KEY", KEY)
    monkeypatch.setenv("LLM_API_KEY", "llm-secret-ABCDEFGH")
    s = make()
    for text in (repr(s), str(s), str(s.safe_summary()), s.model_dump_json(), repr(s.sie_api_key)):
        assert KEY not in text and "llm-secret-ABCDEFGH" not in text


def test_registered_secret_is_redacted_in_text_and_errors(monkeypatch):
    monkeypatch.setenv("SIE_API_KEY", KEY)
    make()
    assert redact(f"header Authorization: Bearer {KEY}").count(KEY) == 0
    assert REDACTED in redact(f"x {KEY} y")
    err = ConfigError(f"boom {KEY}")
    assert KEY not in str(err)


def test_pattern_redaction_without_registration():
    assert "sk-abcdefghijklmnop" not in redact("key=sk-abcdefghijklmnop")
    assert "hunter22222" not in redact('{"api_key": "hunter22222"}')
