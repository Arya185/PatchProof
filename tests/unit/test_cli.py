import pytest

from patchproof.cli import main


def test_cases_list_and_validate(capsys):
    assert main(["cases", "list"]) == 0
    assert main(["cases", "validate"]) == 0
    out = capsys.readouterr().out
    assert "sympy__sympy-20590" in out and "private evaluation files were not read" in out


def test_cases_prepare_unknown_case(capsys):
    assert main(["cases", "prepare", "--case", "nope__nope-1"]) == 1


def test_security_demo_blocks_before_execution(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("PATCHPROOF_AUDIT_DIR", str(tmp_path / "audit"))
    assert main(["security", "demo"]) == 0
    out = capsys.readouterr().out
    assert out.count("BLOCKED") >= 5 and "invoked 0 times" in out
    assert (tmp_path / "audit" / "security_demo.jsonl").exists()


def test_doctor_live_sie_without_key_reports_blocked_not_success(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("PATCHPROOF_AUDIT_DIR", str(tmp_path / "audit"))
    monkeypatch.setenv("SIE_API_KEY", "")  # env overrides any local .env: forces the BLOCKED path
    rc = main(["doctor", "--live-sie"])
    out = capsys.readouterr().out
    assert "[BLOCKED] authentication/model discovery" in out
    assert "[PASS   ] authentication" not in out and "[PASS   ] embeddings" not in out
    assert rc in (1, 2)


def test_doctor_without_flag_marks_live_sie_skipped(capsys):
    main(["doctor"])
    out = capsys.readouterr().out
    assert "[SKIPPED] live SIE" in out and "NOT verified" in out
    assert "sk-" not in out


def test_unknown_command_exits():
    with pytest.raises(SystemExit):
        main(["bogus"])
