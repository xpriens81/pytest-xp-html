import os
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import pytest
from .masking import MASK, env_secrets, is_sensitive, mask_text
from .renderer import render_wize_email, render_wize_html

_ACRONYMS = {
    "ui", "api", "db", "sql", "sso", "jwt",
    "qa", "uat", "e2e", "http", "https", "rest", "graphql",
}

_ENV_CANDIDATES = (
    "TEST_ENV",
    "APP_ENV",
    "ENV",
    "ENVIRONMENT",
    "STAGE",
    "TARGET_ENV",
)


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("xp-html", "XP HTML & Email Reporting")
    group.addoption(
        "--xp-html",
        action="store",
        dest="xp_html_path",
        default=None,
        help="Path to write the standalone HTML report.",
    )
    group.addoption(
        "--xp-email",
        action="store",
        dest="xp_email_path",
        default=None,
        help="Path to write the Outlook/Gmail-safe inline-CSS HTML email report.",
    )
    group.addoption(
        "--xp-env",
        action="store",
        dest="xp_env",
        default=None,
        help="Override environment name shown in the report banner (e.g., UAT, PROD).",
    )

    parser.addini("xp_env", "Default environment name for pytest-xp-html", default="")
    parser.addini(
        "xp_env_var",
        "Name of an OS environment variable holding the target environment (e.g. TEST_ENV)",
        default="",
    )


def _resolve_environment(config: pytest.Config) -> str:
    cli_env = config.getoption("xp_env")
    if cli_env:
        return cli_env.strip()

    linked_var = config.getini("xp_env_var").strip()
    if linked_var and os.getenv(linked_var):
        return os.getenv(linked_var, "").strip()

    ini_env = config.getini("xp_env").strip()
    if ini_env:
        return ini_env

    for candidate in _ENV_CANDIDATES:
        val = os.getenv(candidate)
        if val and val.strip():
            return val.strip()

    return "QA"


def _write_notice(ns: object, notice: str) -> None:
    env = getattr(ns, "xp_env", None) or "Unknown"
    for path, render in (
        (getattr(ns, "xp_html_path", None), render_wize_html),
        (getattr(ns, "xp_email_path", None), render_wize_email),
    ):
        if not path:
            continue
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(render([], 0, env, notice=notice), encoding="utf-8")
        except OSError:
            pass  # never hide pytest's own error


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_load_initial_conftests(early_config: pytest.Config):
    """Replace any old report first, so a run that dies early can't leave it behind."""
    ns = early_config.known_args_namespace
    skip = (
        "PYTEST_XDIST_WORKER" in os.environ
        or getattr(ns, "help", False)
        or getattr(ns, "version", False)
    )
    if not skip:
        _write_notice(ns, "The test run did not finish. Check the console or CI log for "
                          "configuration, option or crash errors.")
    outcome = yield
    if not skip and outcome.excinfo:
        error = outcome.excinfo[1]
        cause = getattr(error, "cause", error)
        reason = mask_text(f"{type(cause).__name__}: {cause}", env_secrets())
        _write_notice(ns, f"pytest could not start. Check your conftest.py. {reason}")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "xp(module, area, tc, desc, comment): configure structured report metadata",
    )
    html_path = config.getoption("xp_html_path")
    email_path = config.getoption("xp_email_path")

    # Registered on xdist workers too: they build rows, the controller writes files.
    if html_path or email_path:
        env_name = _resolve_environment(config)
        config._xp_reporter = XPReportCollector(html_path, email_path, env_name)
        config.pluginmanager.register(config._xp_reporter, "xp_reporter_instance")


def pytest_unconfigure(config: pytest.Config) -> None:
    reporter = getattr(config, "_xp_reporter", None)
    if reporter:
        del config._xp_reporter
        config.pluginmanager.unregister(reporter)


class XPTestContext:
    """Fixture object allowing tests to customize Desc, Comments, or WARN state at runtime."""

    def __init__(self) -> None:
        self.desc: Optional[str] = None
        self.area: Optional[str] = None
        self.tc: Optional[str] = None
        self.comment: Optional[str] = None
        self.url: Optional[str] = None
        self.is_warn: bool = False

    def expect(self, expected: object, actual: object, label: str = "") -> None:
        prefix = f"{label} - " if label else ""
        if is_sensitive(label):
            expected, actual = MASK, MASK
        self.comment = f"{prefix}Expected: {expected}, Got: {actual}"

    def warn(self, message: str) -> None:
        self.is_warn = True
        self.comment = message


@pytest.fixture
def xp_info(request: pytest.FixtureRequest) -> XPTestContext:
    ctx = XPTestContext()
    request.node._xp_ctx = ctx
    return ctx


def _truncate_param(val: object, max_len: int = 12) -> str:
    text = mask_text(str(val)).strip()
    return text if len(text) <= max_len else f"{text[:max_len - 1]}…"


def _format_default_desc(item: pytest.Item, params: dict) -> str:
    base = getattr(item, "originalname", None) or item.name.split("[")[0]
    if params:
        formatted_params = " | ".join(_truncate_param(v) for v in params.values())
        return f"{base}\n[{formatted_params}]"
    if "[" in item.name and item.name.endswith("]"):
        raw_params = item.name.split("[", 1)[1][:-1]
        parts = [_truncate_param(p) for p in raw_params.split("-")]
        return f"{base}\n[{' | '.join(parts)}]"
    return item.name


def _safe_format(template: Optional[str], params: dict) -> str:
    if not template:
        return ""
    if not params:
        return template
    try:
        return template.format(**params)
    except (KeyError, ValueError):
        return template


def _humanize_label(raw: str) -> str:
    clean = re.sub(r"^test_|_test$", "", raw.strip())
    words = [w for w in re.split(r"[_\-\s]+", clean) if w]
    if not words:
        return "General"
    return " ".join(w.upper() if w.lower() in _ACRONYMS else w.capitalize() for w in words)


def _infer_module_and_area(item: pytest.Item, rootpath: Path) -> Tuple[str, str]:
    item_path = getattr(item, "path", None) or Path(str(item.fspath))
    try:
        rel_path = item_path.relative_to(rootpath)
    except ValueError:
        try:
            rel_path = item_path.resolve().relative_to(rootpath.resolve())
        except ValueError:
            rel_path = item_path

    parts = list(rel_path.parts)
    if parts and parts[0].lower() in ("tests", "test"):
        parts = parts[1:]

    if len(parts) >= 3:
        return _humanize_label(parts[0]), _humanize_label(parts[1])

    if len(parts) == 2:
        file_stem = Path(parts[1]).stem
        return _humanize_label(parts[0]), _humanize_label(file_stem)

    file_stem = Path(parts[0]).stem if parts else "General"
    func_base = (getattr(item, "originalname", None) or item.name).split("[")[0]
    return _humanize_label(file_stem), _humanize_label(func_base)


def _extract_failure_comment(longrepr: object) -> str:
    if not longrepr:
        return "Execution Failed"
    text = str(longrepr)
    for line in reversed(text.splitlines()):
        clean = line.strip()
        # Strip leading 'E' marker and optional 'AssertionError:' prefix
        stripped = re.sub(r"^E\s+", "", clean)
        stripped = re.sub(r"^AssertionError:\s*", "", stripped)

        match = re.match(r"^assert\s+(.+?)\s*==\s*(.+)$", stripped)
        if match:
            return f"Expected: {match.group(2)}, Got: {match.group(1)}"

        if clean.startswith(("E   AssertionError:", "AssertionError:")):
            return stripped if stripped else "Execution Failed"

    return "Execution Failed"


def _find_traces(item: pytest.Item, report: pytest.TestReport) -> List[str]:
    """Playwright trace files for a test, relative to where pytest was run."""
    found = [str(v) for k, v in report.user_properties if k == "playwright_trace"]
    if not found:
        # pytest-playwright < 0.10.0: look in the test's own output folder.
        output = (getattr(item, "funcargs", None) or {}).get("output_path")
        if output:
            found = [str(p) for p in sorted(Path(output).glob("trace*.zip"))]

    base = str(item.config.invocation_params.dir)
    traces: List[str] = []
    for raw in found:
        try:
            rel = os.path.relpath(os.path.join(base, raw), base)
        except ValueError:  # another Windows drive: never expose the full path
            rel = os.path.join(Path(raw).parent.name, Path(raw).name)
        rel = Path(rel).as_posix()
        if rel not in traces:
            traces.append(rel)
    return traces


class XPReportCollector:
    def __init__(
        self,
        html_path: Optional[str],
        email_path: Optional[str],
        env_name: str,
    ) -> None:
        self.html_path = Path(html_path) if html_path else None
        self.email_path = Path(email_path) if email_path else None
        self.env_name = mask_text(env_name, env_secrets())
        self.results: List[dict] = []
        self.start_time = time.time()
        self._area_counters: Dict[Tuple[str, str], int] = defaultdict(int)

    def _resolve_tc_no(self, module: str, area: str, explicit_tc: str) -> str:
        if explicit_tc:
            return explicit_tc
        self._area_counters[(module, area)] += 1
        return f"TC{self._area_counters[(module, area)]:03d}"

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        # Every xdist worker collects the same list, so this index is stable.
        for index, item in enumerate(session.items):
            item._xp_order = index

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item: pytest.Item, call: pytest.CallInfo):
        outcome = yield
        report = outcome.get_result()

        # Traces are saved during teardown, after the test's row is created.
        if report.when == "teardown":
            traces = [mask_text(t, env_secrets()) for t in _find_traces(item, report)]
            if traces:
                report.xp_traces = traces

        is_terminal_phase = (
            report.when == "call"
            or (report.when == "setup" and report.outcome in ("failed", "skipped"))
            or (report.when == "teardown" and report.failed)
        )
        # "rerun" is an unfinished attempt (pytest-rerunfailures), not a pass.
        if not is_terminal_phase or report.outcome == "rerun":
            return

        marker = item.get_closest_marker("xp")
        kwargs = marker.kwargs if marker else {}
        params = dict(item.callspec.params) if hasattr(item, "callspec") else {}
        ctx: Optional[XPTestContext] = getattr(item, "_xp_ctx", None)

        # Hide secret parameters before they are formatted or shortened.
        secrets = env_secrets()
        for name, value in list(params.items()):
            if is_sensitive(name):
                if len(str(value)) >= 4:
                    secrets.add(str(value))
                params[name] = MASK

        inferred_mod, inferred_area = _infer_module_and_area(item, item.config.rootpath)

        module = _safe_format(kwargs.get("module") or inferred_mod, params)
        raw_area = (ctx.area if ctx and ctx.area else None) or kwargs.get("area") or inferred_area
        area = _safe_format(raw_area, params)

        raw_tc = (ctx.tc if ctx and ctx.tc else None) or kwargs.get("tc", "")
        explicit_tc = _safe_format(raw_tc, params)

        raw_desc = (ctx.desc if ctx and ctx.desc else None) or kwargs.get("desc")
        # description = _safe_format(raw_desc, params) if raw_desc else item.name
        description = _safe_format(raw_desc, params) if raw_desc else _format_default_desc(item, params)
        resolved_url = ctx.url.strip() if (ctx and ctx.url) else ""

        if report.failed:
            status = "FAIL"
        elif report.skipped:
            status = "INFO"
        elif ctx and ctx.is_warn:
            status = "WARN"
        else:
            status = "PASS"

        raw_comment = (ctx.comment if ctx and ctx.comment else None) or kwargs.get("comment")
        if raw_comment:
            comment = _safe_format(raw_comment, params)
        elif status == "FAIL":
            comment = _extract_failure_comment(report.longrepr)
        elif status == "INFO":
            comment = "Test Skipped"
        elif status == "WARN":
            comment = "Executed with Warnings"
        else:
            comment = "Executed Successfully"

        module, area, explicit_tc, description, comment, resolved_url = (
            mask_text(value, secrets)
            for value in (module, area, explicit_tc, description, comment, resolved_url)
        )

        # Custom report attributes are serialized from xdist workers to the controller.
        report.xp_row = {
            "nodeid": report.nodeid,
            "order": getattr(item, "_xp_order", 0),
            "module": module,
            "area": area,
            "tc": explicit_tc,
            "description": description,
            "duration": round(report.duration, 2),
            "status": status,
            "comments": comment,
            "url": resolved_url,
        }

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        row = getattr(report, "xp_row", None)
        if row:
            self.results.append(dict(row))
        elif report.failed and report.when == "???":
            # xdist reports a crashed worker this way, without running our hook.
            self.results.append({
                "order": float("inf"),
                "module": "Crashed",
                "area": "Worker",
                "tc": "",
                "description": report.nodeid.split("[")[0],
                "duration": 0,
                "status": "FAIL",
                "comments": "Worker crashed while running this test",
                "url": "",
            })

        traces = getattr(report, "xp_traces", None)
        if traces:
            for row in self.results:
                if (row.get("nodeid") == report.nodeid and row["status"] == "FAIL"
                        and not row.get("traced")):
                    row["comments"] += "".join(f"\nTraceLog: {t}" for t in traces)
                    row["traced"] = True

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        # A file that can't be imported has no tests to report, so add a row.
        if not report.failed:
            return
        errors = [l[1:].strip() for l in str(report.longrepr).splitlines() if l.startswith("E ")]
        self._add_failure(-1, "Collection", "Errors", report.nodeid,
                          mask_text(errors[-1], env_secrets()) if errors else "Collection failed")

    def _add_failure(self, order: float, module: str, area: str, desc: str, comment: str) -> None:
        self.results.append({
            "order": order, "module": module, "area": area, "tc": "",
            "description": desc, "duration": 0, "status": "FAIL",
            "comments": comment, "url": "",
        })

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        if hasattr(session.config, "workerinput"):
            return

        # 0 = passed, 5 = no tests collected. Anything else must not look green.
        code = int(session.exitstatus)
        if code not in (0, 5) and not any(r["status"] == "FAIL" for r in self.results):
            self._add_failure(float("inf"), "Session", "Run", "Test run",
                              f"Run ended with exit code {code}")

        # Parallel results arrive in completion order: sort, then number.
        self.results.sort(key=lambda r: r["order"])
        self._area_counters.clear()
        for row in self.results:
            row["tc"] = self._resolve_tc_no(row["module"], row["area"], row["tc"])

        total_duration = round(time.time() - self.start_time, 2)

        if self.html_path:
            self.html_path.parent.mkdir(parents=True, exist_ok=True)
            self.html_path.write_text(
                render_wize_html(self.results, total_duration, self.env_name),
                encoding="utf-8",
            )

        if self.email_path:
            self.email_path.parent.mkdir(parents=True, exist_ok=True)
            self.email_path.write_text(
                render_wize_email(self.results, total_duration, self.env_name),
                encoding="utf-8",
            )