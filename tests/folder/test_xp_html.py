import pytest

pytest_plugins = ["pytester"]


def test_folder_inference_and_auto_tc_numbering(pytester: pytest.Pytester) -> None:
    """Verifies 3-tier folder inference (tests/<mod>/<area>, tests/<mod>, tests/) and per-area TC001 reset."""
    # Tier 1: tests/<module>/<area>/*.py -> Module: UI, Area: Auth
    ui_auth = pytester.path / "tests" / "ui" / "auth"
    ui_auth.mkdir(parents=True)

    (ui_auth / "__init__.py").write_text("", encoding="utf-8")
    (ui_auth / "test_login.py").write_text(
        """
def test_valid_login():
    assert True

def test_logout():
    assert True
""",
        encoding="utf-8",
    )

    # Tier 2: tests/<module>/*.py -> Module: API, Area: Orders
    api_dir = pytester.path / "tests" / "api"
    api_dir.mkdir(parents=True)
    (api_dir / "__init__.py").write_text("", encoding="utf-8")
    (api_dir / "test_orders.py").write_text(
        """
def test_create_order():
    assert True
""",
        encoding="utf-8",
    )

    # Tier 3: tests/*.py -> Module: Smoke, Area: Healthcheck
    (pytester.path / "tests" / "test_smoke.py").write_text(
        """
def test_healthcheck():
    assert True
""",
        encoding="utf-8",
    )

    report_file = pytester.path / "out" / "report.html"
    email_file = pytester.path / "out" / "email.html"

    result = pytester.runpytest_subprocess(
        f"--xp-html={report_file}",
        f"--xp-email={email_file}",
    )
    assert result.ret == 0
    assert report_file.exists()
    assert email_file.exists()

    html_content = report_file.read_text(encoding="utf-8")
    assert "Automated Test Execution Report - PASS" in html_content
    assert "GREEN" in html_content

    # Check inferred modules
    assert "UI - Execution Status" in html_content
    assert "API - Execution Status" in html_content
    assert "Smoke - Execution Status" in html_content

    # Check rowspan="2" for UI -> Auth (2 tests) and TC numbering
    assert '<td rowspan="2" class="area-cell">Auth</td>' in html_content
    assert '<td class="tc-cell">TC001</td>' in html_content
    assert '<td class="tc-cell">TC002</td>' in html_content
    assert '<td rowspan="1" class="area-cell">Orders</td>' in html_content
    assert '<td rowspan="1" class="area-cell">Healthcheck</td>' in html_content


def test_parameterized_desc_and_shared_tc(pytester: pytest.Pytester) -> None:
    """Verifies parameterized descriptions, shared TC numbers across params, and rowspan grouping."""
    pytester.makepyfile(
        test_param="""
import pytest

@pytest.mark.parametrize("userId, expectedState", [
    ("usr_01", "ACTIVE"),
    ("usr_02", "LOCKED"),
])
@pytest.mark.xp(
    module="UI",
    area="Auth",
    desc="Authentication for {userId}-{expectedState}",
)
def test_auth_states(userId, expectedState):
    assert expectedState in ("ACTIVE", "LOCKED")
"""
    )

    report_file = pytester.path / "report.html"
    result = pytester.runpytest_subprocess(f"--xp-html={report_file}")
    assert result.ret == 0

    content = report_file.read_text(encoding="utf-8")
    assert "Authentication for usr_01-ACTIVE" in content
    assert "Authentication for usr_02-LOCKED" in content
    assert '<td rowspan="2" class="area-cell">Auth</td>' in content
    assert content.count('<td class="tc-cell">TC001</td>') == 1
    assert "TC002" in content


def test_xp_info_expect_warn_and_failure_parsing(pytester: pytest.Pytester) -> None:
    """Verifies xp_info.expect(), xp_info.warn(), automatic assert X == Y extraction, and RED/AMBER badges."""
    pytester.makepyfile(
        test_statuses="""
import pytest

@pytest.mark.xp(module="API", area="Users", desc="Explicit expect mismatch")
def test_explicit_expect(xp_info):
    xp_info.expect(expected=200, actual=401, label="Login API")
    assert 401 == 200

@pytest.mark.xp(module="API", area="Users", desc="Auto parsed assertion")
def test_auto_assert():
    actual = "PENDING"
    expected = "APPROVED"
    assert actual == expected

@pytest.mark.xp(module="API", area="Orders", desc="Soft warning case")
def test_soft_warn(xp_info):
    xp_info.warn("Order created, but not verified")

@pytest.mark.skip(reason="Not ready")
@pytest.mark.xp(module="API", area="Orders", desc="Skipped case")
def test_skipped_case():
    pass
"""
    )

    report_file = pytester.path / "report.html"
    email_file = pytester.path / "email.html"
    result = pytester.runpytest_subprocess(
        f"--xp-html={report_file}",
        f"--xp-email={email_file}",
    )
    assert result.ret == 1

    html_content = report_file.read_text(encoding="utf-8")
    email_content = email_file.read_text(encoding="utf-8")

    # Overall status should be FAIL / RED because 2 tests failed
    assert "Automated Test Execution Report - FAIL" in html_content
    assert "RED" in html_content

    # Comments verification
    assert "Login API - Expected: 200, Got: 401" in html_content
    assert "Expected: &#x27;APPROVED&#x27;, Got: &#x27;PENDING&#x27;" in html_content
    assert "Order created, but not verified" in html_content
    assert "Test Skipped" in html_content

    # Email HTML must not contain <style> or <script> tags
    assert "<style" not in email_content.lower()
    assert "<script" not in email_content.lower()
    assert 'bgcolor="#f4f6f9"' in email_content


def test_amber_overall_status_when_only_warnings(pytester: pytest.Pytester) -> None:
    """Verifies that WARN/SKIP with zero failures produces AMBER overall status."""
    pytester.makepyfile(
        test_warn_only="""
import pytest

@pytest.mark.xp(module="Smoke", area="Check")
def test_ok():
    assert True

@pytest.mark.xp(module="Smoke", area="Check")
def test_warn(xp_info):
    xp_info.warn("Latency slightly high")
"""
    )

    report_file = pytester.path / "report.html"
    result = pytester.runpytest_subprocess(f"--xp-html={report_file}")
    assert result.ret == 0

    content = report_file.read_text(encoding="utf-8")
    assert "Automated Test Execution Report - WARN" in content
    assert "AMBER" in content


def test_environment_resolution_chain(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifies priority: --xp-env > xp_env_var > xp_env > OS env vars > QA."""
    pytester.makepyfile(
        test_env="""
def test_dummy():
    assert True
"""
    )

    # 1. Linked OS variable via pytest.ini (xp_env_var = CUSTOM_STAGE)
    pytester.makeini(
        """
[pytest]
xp_env_var = CUSTOM_STAGE
xp_env = INI_FALLBACK
"""
    )
    monkeypatch.setenv("CUSTOM_STAGE", "STAGING-LINKED")
    r1 = pytester.path / "r1.html"
    pytester.runpytest_subprocess(f"--xp-html={r1}")
    assert "Environment: <strong>STAGING-LINKED</strong>" in r1.read_text(encoding="utf-8")

    # 2. CLI --xp-env overrides xp_env_var
    r2 = pytester.path / "r2.html"
    pytester.runpytest_subprocess(f"--xp-html={r2}", "--xp-env=PROD-CLI")
    assert "Environment: <strong>PROD-CLI</strong>" in r2.read_text(encoding="utf-8")

    # 3. Unset CUSTOM_STAGE -> falls back to xp_env in pytest.ini
    monkeypatch.delenv("CUSTOM_STAGE")
    r3 = pytester.path / "r3.html"
    pytester.runpytest_subprocess(f"--xp-html={r3}")
    assert "Environment: <strong>INI_FALLBACK</strong>" in r3.read_text(encoding="utf-8")


def test_xss_escaping_and_missing_format_keys(pytester: pytest.Pytester) -> None:
    """Verifies HTML special characters are escaped and unknown {keys} in desc do not crash."""
    pytester.makepyfile(
        test_edge="""
import pytest

@pytest.mark.xp(
    module="UI <script>alert(1)</script>",
    area="Auth & Security",
    desc="Unmatched placeholder {does_not_exist}",
)
def test_xss(xp_info):
    xp_info.comment = '<img src=x onerror=alert("xss")>'
"""
    )

    report_file = pytester.path / "report.html"
    result = pytester.runpytest_subprocess(f"--xp-html={report_file}", "--xp-env=UAT&1")
    assert result.ret == 0

    content = report_file.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in content
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in content
    assert "Auth &amp; Security" in content
    assert "Unmatched placeholder {does_not_exist}" in content
    assert "&lt;img src=x onerror=alert(&quot;xss&quot;)&gt;" in content
    assert "UAT&amp;1" in content