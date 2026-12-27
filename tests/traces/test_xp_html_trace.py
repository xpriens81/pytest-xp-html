"""Trace paths are added to failed rows only. Playwright itself is not needed."""
import pytest

pytest_plugins = ["pytester"]


@pytest.mark.parametrize("source", ["property", "folder"])
@pytest.mark.parametrize("workers", [0, 2])
def test_trace_path_on_failed_rows_only(pytester, source, workers):
    if workers:
        pytest.importorskip("xdist")
    pytester.makeconftest(
        f"""
        import pytest

        @pytest.fixture
        def output_path(request):
            return request.config.invocation_params.dir / "test-results" / request.node.name

        @pytest.fixture
        def traced(request, output_path):
            yield
            output_path.mkdir(parents=True)
            trace = output_path / "trace.zip"
            trace.write_bytes(b"")
            if "{source}" == "property":
                request.node.user_properties.append(("playwright_trace", str(trace)))
        """
    )
    pytester.makepyfile(
        """
        def test_bad(traced):
            assert False

        def test_good(traced):
            pass
        """
    )
    args = ["-n", str(workers)] if workers else []
    pytester.runpytest_subprocess("--xp-html=report.html", *args)

    report = (pytester.path / "report.html").read_text(encoding="utf-8")
    assert "<br/><strong>TraceLog:</strong> <em>test-results/test_bad/trace.zip</em>" in report
    assert "test-results/test_good" not in report