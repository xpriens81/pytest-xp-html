"""Parallel runs must produce the same report rows as serial runs."""
import re

import pytest

pytest.importorskip("xdist")
pytest_plugins = ["pytester"]


def _rows(path):
    """Table cells in order, without the timing cells."""
    cells = re.findall(r"<td[^>]*>(.*?)</td>", path.read_text(encoding="utf-8"), re.S)
    return [c for c in cells if not c.endswith("sec")]


def test_parallel_report_matches_serial(pytester):
    pytester.makepyfile(
        """
        import time
        import pytest

        @pytest.mark.parametrize("delay", [0.3, 0.2, 0.1, 0.0])
        @pytest.mark.xp(module="UI", area="Auth", desc="Delay {delay}")
        def test_order(delay):
            time.sleep(delay)

        def test_fail(xp_info):
            xp_info.expect(200, 401)
            assert False

        def test_skip():
            pytest.skip("later")
        """
    )
    pytester.runpytest_subprocess("--xp-html=serial.html")
    result = pytester.runpytest_subprocess("-n", "3", "--xp-html=parallel.html")

    result.assert_outcomes(passed=4, failed=1, skipped=1)
    serial = _rows(pytester.path / "serial.html")
    assert "TC004" in serial
    assert _rows(pytester.path / "parallel.html") == serial
