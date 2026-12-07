import pytest

from patchproof.product.ingest import (
    IngestError,
    check_destination,
    hardened_git_env,
    parse_github_url,
    validate_ref,
)


@pytest.mark.parametrize("url,full", [
    ("https://github.com/psf/requests", "psf/requests"), ("https://github.com/psf/requests.git", "psf/requests"),
    ("https://github.com/a-b/c_d.e/", "a-b/c_d.e"),
])
def test_valid_urls(url, full):
    r = parse_github_url(url)
    assert r.full_name == full and r.canonical_remote == f"https://github.com/{full}.git"


@pytest.mark.parametrize("url", [
    "http://github.com/o/r", "ssh://git@github.com/o/r", "git://github.com/o/r", "file:///etc/passwd", "ftp://github.com/o/r",
    "https://github.com.evil.com/o/r", "https://evil.com/github.com/o/r", "https://githubXcom/o/r", "https://github.com@evil.com/o/r",
    "https://user:pw@github.com/o/r", "https://github.com:8443/o/r", "https://github.com:443/o/r", "https://github.com/o/r?x=1",
    "https://github.com/o/r#frag", "https://github.com/o/r/tree/main", "https://github.com/o", "https://github.com//r",
    "https://github.com/../r", "https://github.com/o/..", "https://github.com/o/%2e%2e", "https://localhost/o/r",
    "https://127.0.0.1/o/r", "https://[::1]/o/r", "https://10.0.0.1/o/r", "https://169.254.169.254/o/r", "https://GITHUB.COM/o/r",
    "https://github.com/-o/r", "https://github.com/o/--upload-pack=x", "https://github.com/o/r\nhttps://evil", "", "-oProxyCommand=x",
    "https://github.com/o\\r",
])
def test_invalid_urls(url):
    with pytest.raises(IngestError):
        parse_github_url(url)


@pytest.mark.parametrize("ref", [None, "", "main", "v1.2.3", "feature/x-y", "a" * 40])
def test_valid_refs(ref):
    validate_ref(ref)


@pytest.mark.parametrize("ref", ["--upload-pack=x", "-h", "main..dev", "a b", "x;rm", "$(id)", "main\n", "@{u}", "HEAD@{1}", "a//b", "x.lock", "x/", "x.", "/abs", "..", ".hidden", "a/.b", "é", "a" * 201])
def test_invalid_refs(ref):
    with pytest.raises(IngestError):
        validate_ref(ref)


def test_destination_checks():
    check_destination(lambda h: ["140.82.112.3"])
    for bad in (["127.0.0.1"], ["10.1.2.3"], ["169.254.169.254"], ["::1"], ["192.168.0.5"], [], ["140.82.112.3", "10.0.0.1"]):
        with pytest.raises(IngestError):
            check_destination(lambda h, b=bad: b)


def test_git_env_has_no_credentials(tmp_path, monkeypatch):
    for k in ("GITHUB_TOKEN", "GH_TOKEN", "SIE_API_KEY", "LLM_API_KEY", "SSH_AUTH_SOCK", "GIT_ASKPASS", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(k, "SECRET")
    env = hardened_git_env(tmp_path, "https")
    assert not any("SECRET" in v for v in env.values())
    assert env["HOME"] == str(tmp_path) and env["GIT_ALLOW_PROTOCOL"] == "https" and env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_CONFIG_GLOBAL"] == "/dev/null" and env["GIT_ASKPASS"] == "/usr/bin/false"
