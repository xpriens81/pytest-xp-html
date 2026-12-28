"""Secret masking, totals and startup failures."""
import pytest

pytest_plugins = ["pytester"]


@pytest.fixture(autouse=True)
def not_a_worker(monkeypatch):
    # Inner runs would otherwise inherit this when the suite runs with -n.
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)


def test_secrets_are_masked(pytester, monkeypatch):
    monkeypatch.setenv("DEMO_API_TOKEN", "envsecret123")
    pytester.makepyfile(
        """
        import os
        import pytest

        @pytest.mark.parametrize("password", ["hunter2-very-long-value"])
        def test_param(password, xp_info):
            xp_info.url = "https://example.com/r?access_token=urlsecret123"
            xp_info.comment = f"used {password} and {os.environ['DEMO_API_TOKEN']}"

        def test_header(xp_info):
            xp_info.comment = "Authorization: Bearer abcdefgh12345678"
        """
    )
    pytester.runpytest_subprocess("--xp-html=r.html", "--xp-email=e.html")

    for name in ("r.html", "e.html"):
        report = (pytester.path / name).read_text(encoding="utf-8")
        for secret in ("hunter2", "envsecret123", "urlsecret123", "abcdefgh12345678"):
            assert secret not in report
        assert "****" in report
        assert "Total: 2" in report


def test_broken_conftest_replaces_old_report(pytester):
    (pytester.path / "r.html").write_text("OLD REPORT", encoding="utf-8")
    pytester.makeconftest("import module_that_does_not_exist")
    result = pytester.runpytest_subprocess("--xp-html=r.html")

    assert result.ret != 0
    report = (pytester.path / "r.html").read_text(encoding="utf-8")
    assert "OLD REPORT" not in report
    assert "Report - WARN" in report
    assert "module_that_does_not_exist" in report
