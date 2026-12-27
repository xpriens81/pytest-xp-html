"""Totals, and no false PASS."""
import re

import pytest

pytest_plugins = ["pytester"]


def _run(pytester, workers):
    args = []
    if workers:
        pytest.importorskip("xdist")
        args = ["-n", str(workers)]
    pytester.runpytest_subprocess("--xp-html=r.html", *args)
    html = (pytester.path / "r.html").read_text(encoding="utf-8")
    title = re.search(r"<title>.* - (\w+)</title>", html).group(1)
    return title, html


@pytest.mark.parametrize("workers", [0, 2])
def test_totals_count_each_test_once(pytester, workers):
    pytester.makepyfile(
        """
        import pytest

        @pytest.fixture
        def bad_teardown():
            yield
            raise RuntimeError("teardown")

        def test_ok():
            pass

        def test_bad(bad_teardown):
            assert False

        def test_warn(xp_info):
            xp_info.warn("slow")

        def test_skip():
            pytest.skip("later")
        """
    )
    title, html = _run(pytester, workers)
    assert title == "FAIL"
    for count in ("Passed: 1", "Failed: 1", "Warnings: 1", "Skipped: 1"):
        assert count in html


@pytest.mark.parametrize("workers", [0, 2])
def test_import_error_is_fail(pytester, workers):
    pytester.makepyfile(test_broken="import module_that_does_not_exist")
    title, html = _run(pytester, workers)
    assert title == "FAIL"
    assert "module_that_does_not_exist" in html


@pytest.mark.parametrize("source", ["", "import pytest\ndef test_s():\n    pytest.skip('x')\n"])
def test_nothing_ran_is_warn(pytester, source):
    if source:
        pytester.makepyfile(source)
    title, _ = _run(pytester, 0)
    assert title == "WARN"


def test_failed_exit_code_is_fail(pytester):
    pytester.makeconftest(
        """
        def pytest_sessionfinish(session):
            session.exitstatus = 1
        """
    )
    pytester.makepyfile("def test_ok():\n    pass")
    title, html = _run(pytester, 0)
    assert title == "FAIL"
    assert "exit code 1" in html
