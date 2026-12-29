import os
import re
import socket
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import pytest
from .integrations import ReportSummary, smtp
from .integrations.smtp import SmtpSettings, split_addresses
from .masking import MASK, env_secrets, is_sensitive, mask_text
from .renderer import (
    DEFAULT_TITLE,
    count_tests,
    overall_status,
    render_email_summary,
    render_wize_email,
    render_wize_html,
)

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

    for name, help_text in (
        ("xp_report_title", "Report title, used in reports and the email subject."),
        ("xp_smtp_server", "SMTP server. Email is sent when this and a recipient are set."),
        ("xp_smtp_port", "SMTP port (default 25)."),
        ("xp_smtp_from", "Sender address."),
        ("xp_smtp_to", "Recipients, comma-separated."),
        ("xp_smtp_cc", "CC recipients, comma-separated."),
        ("xp_smtp_subject", "Subject template: {env} {status} {title} {total} {failed} "
                            "{passed} {warnings} {skipped}."),
        ("xp_smtp_on", "true (default) or false, to switch email sending off."),
    ):
        flag = "--" + name.replace("_", "-")
        group.addoption(flag, action="store", dest=name, default=None, help=help_text)
        parser.addini(name, help_text, default="")

    only_help = "Send email only when the overall status is FAIL, or the run did not start."
    group.addoption("--xp-smtp-only-on-failure", action="store_true",
                    dest="xp_smtp_only_on_failure", default=False, help=only_help)
    parser.addini("xp_smtp_only_on_failure", only_help, type="bool", default=False)


def _warn(message: str) -> None:
    # A printed line, not warnings.warn: -W error must not turn this into a failure.
    sys.stderr.write(f"\npytest-xp-html: {mask_text(message, env_secrets())}\n")


def _option(config: pytest.Config, ns: object, name: str) -> str:
    """Command line first, then the ini file."""
    value = getattr(ns, name, None) or config.getini(name)
    return str(value or "").strip()


def _report_title(config: pytest.Config, ns: object) -> str:
    return mask_text(_option(config, ns, "xp_report_title"), env_secrets()) or DEFAULT_TITLE


def _smtp_settings(config: pytest.Config, ns: object) -> Optional[SmtpSettings]:
    """Returns None when email is not configured or is switched off."""
    switch = _option(config, ns, "xp_smtp_on").lower() or "true"
    server = _option(config, ns, "xp_smtp_server")
    to = split_addresses(_option(config, ns, "xp_smtp_to"))
    if switch in ("false", "0", "no", "off") or not (server or to):
        return None
    if switch not in ("true", "1", "yes", "on"):
        _warn("email not sent: --xp-smtp-on must be true or false")
        return None
    if not (server and to):
        _warn("email not sent: both an SMTP server and a recipient are needed")
        return None
    port = _option(config, ns, "xp_smtp_port") or "25"
    try:
        # isdigit() alone accepts characters such as "²" that int() rejects.
        port_number = int(port) if port.isdigit() else None
    except ValueError:
        port_number = None
    if port_number is None:
        _warn("email not sent: SMTP port must be a number")
        return None
    user = os.getenv("XP_SMTP_USER", "")
    sender = _option(config, ns, "xp_smtp_from") or (
        user if "@" in user else f"pytest-xp-html@{socket.getfqdn()}"
    )
    return SmtpSettings(
        server=server,
        port=port_number,
        sender=sender,
        to=to,
        cc=split_addresses(_option(config, ns, "xp_smtp_cc")),
        user=user,
        password=os.getenv("XP_SMTP_PASSWORD", ""),
        subject=mask_text(_option(config, ns, "xp_smtp_subject"), env_secrets()),
        only_on_failure=bool(getattr(ns, "xp_smtp_only_on_failure", False)
                             or config.getini("xp_smtp_only_on_failure")),
    )


def _send_email(
    settings: SmtpSettings, results: List[dict], duration: float,
    env_name: str, title: str, notice: str = "",
) -> None:
    """Never raises: a failed email must not change the test result."""
    try:
        status = overall_status(results)
        if settings.only_on_failure and status != "FAIL" and not notice:
            return
        body_html, body_text = render_email_summary(results, duration, env_name, notice, title)
        summary = ReportSummary(
            title=title, env_name=env_name, status=status,
            counts=count_tests(results), body_html=body_html, body_text=body_text,
            report_html=render_wize_html(results, duration, env_name, notice, title),
            did_not_start=bool(notice),
        )
        refused = smtp.send(summary, settings)
        if refused:
            _warn(f"email refused for: {', '.join(refused)}")
        else:
            _warn(f"report emailed to {len(settings.to) + len(settings.cc)} recipient(s)")
    except Exception as error:
        secrets = env_secrets() | ({settings.password} if settings.password else set())
        _warn("email not sent: " + mask_text(f"{type(error).__name__}: {error}", secrets))


def _send_startup_email(config: pytest.Config, ns: object, reason: str) -> None:
    try:
        settings = _smtp_settings(config, ns)
        if not settings:
            return
        env_name = mask_text(_resolve_environment(config, getattr(ns, "xp_env", None)), env_secrets())
        title = _report_title(config, ns)
    except Exception as error:
        _warn(f"email not sent: {type(error).__name__}")
        return
    _send_email(settings, [], 0, env_name, title, notice=reason)


def _skip_startup(ns: object) -> bool:
    return "PYTEST_XDIST_WORKER" in os.environ or any(
        getattr(ns, name, False) for name in ("help", "version", "collectonly")
    )


def _resolve_environment(config: pytest.Config, cli_env: Optional[str]) -> str:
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


def _write_notice(ns: object, notice: str, title: str = DEFAULT_TITLE) -> None:
    env = getattr(ns, "xp_env", None) or "Unknown"
    for path, render in (
        (getattr(ns, "xp_html_path", None), render_wize_html),
        (getattr(ns, "xp_email_path", None), render_wize_email),
    ):
        if not path:
            continue
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(render([], 0, env, notice=notice, title=title), encoding="utf-8")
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
    title = DEFAULT_TITLE
    if not skip:
        title = _report_title(early_config, ns)
        _write_notice(ns, "The test run did not finish. Check the console or CI log for "
                          "configuration, option or crash errors.", title)
    outcome = yield
    if not skip and outcome.excinfo:
        error = outcome.excinfo[1]
        cause = getattr(error, "cause", error)
        reason = mask_text(f"{type(cause).__name__}: {cause}", env_secrets())
        message = f"pytest could not start. Check your conftest.py. {reason}"
        _write_notice(ns, message, title)
        if not _skip_startup(ns):
            _send_startup_email(early_config, ns, message)


# pytest handles some startup errors itself and returns only an exit code.
_internal_errors: List[BaseException] = []


def pytest_internalerror(excinfo) -> None:
    _internal_errors.append(excinfo.value)


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_cmdline_main(config: pytest.Config):
    """Catches failures after conftest loading, such as an error in pytest_configure."""
    _internal_errors.clear()
    outcome = yield
    listing = any(getattr(config.option, name, False) for name in ("help", "version", "collectonly"))
    if getattr(config, "_xp_session_finished", False) or hasattr(config, "workerinput") or listing:
        return
    error = outcome.excinfo[1] if outcome.excinfo else None
    if error is None:
        if outcome.get_result() in (0, 5):
            return
        error = _internal_errors[0] if _internal_errors else None
    if isinstance(error, KeyboardInterrupt):
        return
    detail = f"{type(error).__name__}: {error}" if error else "See the console or CI log."
    _send_startup_email(config, config.option,
                        mask_text(f"pytest could not start. {detail}", env_secrets()))


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "xp(module, area, tc, desc, comment): configure structured report metadata",
    )
    html_path = config.getoption("xp_html_path")
    email_path = config.getoption("xp_email_path")

    # Workers build rows only; the controller writes files and sends email.
    smtp_settings = None
    if not hasattr(config, "workerinput"):
        smtp_settings = _smtp_settings(config, config.option)
    # A worker needs the collector even though it has no SMTP settings of its own.
    wants_email = any(_option(config, config.option, n) for n in ("xp_smtp_server", "xp_smtp_to"))
    if html_path or email_path or wants_email:
        env_name = _resolve_environment(config, config.getoption("xp_env"))
        config._xp_reporter = XPReportCollector(
            html_path, email_path, env_name,
            _report_title(config, config.option), smtp_settings,
        )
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
        title: str = DEFAULT_TITLE,
        smtp_settings: Optional[SmtpSettings] = None,
    ) -> None:
        self.title = title
        self.smtp_settings = smtp_settings
        self.interrupted = False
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

    def pytest_keyboard_interrupt(self, excinfo) -> None:
        # Session.Interrupted (collection errors) subclasses this, so match the exact type.
        if excinfo.type is KeyboardInterrupt:
            self.interrupted = True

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
        session.config._xp_session_finished = True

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
                render_wize_html(self.results, total_duration, self.env_name, title=self.title),
                encoding="utf-8",
            )

        if self.email_path:
            self.email_path.parent.mkdir(parents=True, exist_ok=True)
            self.email_path.write_text(
                render_wize_email(self.results, total_duration, self.env_name, title=self.title),
                encoding="utf-8",
            )

        # These modes list or set up tests without running them.
        listing_only = any(
            session.config.getoption(name, False)
            for name in ("collectonly", "showfixtures", "show_fixtures_per_test", "setuponly", "setupplan")
        )
        if self.smtp_settings and not (self.interrupted or listing_only):
            _send_email(self.smtp_settings, self.results, total_duration, self.env_name, self.title)