import email
import socketserver
import threading
from datetime import datetime
from email import policy

import pytest

from pytest_xp_html import plugin
from pytest_xp_html.integrations import ReportSummary, smtp

pytest_plugins = ["pytester"]


class _Handler(socketserver.StreamRequestHandler):
    """Just enough SMTP to accept a message. No TLS, like an open relay on port 25."""

    def reply(self, text):
        self.wfile.write(f"{text}\r\n".encode())

    def handle(self):
        self.reply("220 test")
        greeted = False
        for raw in self.rfile:
            command = raw[:4].upper()
            if getattr(self.server, "helo_only", False):
                if command == b"EHLO":
                    self.reply("502 not implemented")
                    continue
                greeted = greeted or command == b"HELO"
                if command == b"MAIL" and not greeted:
                    self.reply("503 send HELO first")
                    continue
            if command == b"DATA":
                self.reply("354 go")
                lines = []
                for line in self.rfile:
                    if line == b".\r\n":
                        break
                    lines.append(line[1:] if line.startswith(b".") else line)
                self.server.messages.append(
                    email.message_from_bytes(b"".join(lines), policy=policy.default))
            self.reply("221 bye" if command == b"QUIT" else "250 ok")
            if command == b"QUIT":
                return


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    # Under -n, child pytest runs would inherit this and behave as workers.
    for name in ("PYTEST_XDIST_WORKER", "XP_SMTP_USER", "XP_SMTP_PASSWORD"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def server():
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Handler) as srv:
        srv.messages = []
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        yield srv
        srv.shutdown()


@pytest.fixture(params=[0, 2], ids=["standalone", "xdist"])
def mode(request):
    """Arguments for the child run: a single process, or a controller with two workers."""
    if not request.param:
        return ()
    pytest.importorskip("xdist")
    return ("-n", str(request.param))


def _args(server, *extra):
    return (
        "--xp-smtp-server=127.0.0.1", f"--xp-smtp-port={server.server_address[1]}",
        "--xp-smtp-to=qa@example.com", "--xp-smtp-from=ci@example.com", "--xp-env=UAT", *extra,
    )


def test_sends_header_body_and_attachment(pytester, server, mode):
    pytester.makepyfile("def test_ok():\n    assert True\n\ndef test_bad():\n    assert 1 == 2\n")
    result = pytester.runpytest_subprocess(
        *mode, *_args(server, "--xp-smtp-cc=lead@example.com", "--xp-report-title=Nightly <Run>"))
    assert result.ret == 1
    (message,) = server.messages
    assert message["Subject"] == (
        "[UAT] - [FAIL] - Nightly <Run> - Total: 2 | Failed: 1 | Passed: 1 | Warnings: 0 | Skipped: 0")
    assert message["Cc"] == "lead@example.com"
    body = message.get_body(("html",)).get_content()
    assert "Nightly &lt;Run&gt;" in body and "xp-table" not in body
    (attachment,) = message.iter_attachments()
    assert attachment.get_filename().startswith("UAT_Nightly_Run-")
    assert "test_bad" in attachment.get_content()


@pytest.mark.parametrize("flag", ["--xp-smtp-on=false", "--xp-smtp-only-on-failure", "--collect-only"])
def test_does_not_send(pytester, server, mode, flag):
    pytester.makepyfile("def test_ok():\n    assert True\n")
    assert pytester.runpytest_subprocess(*mode, *_args(server, flag)).ret == 0
    assert not server.messages


@pytest.mark.parametrize("conftest", [
    "raise RuntimeError('broken')",
    "def pytest_configure(config):\n    raise RuntimeError('broken')",
])
def test_startup_failure_is_emailed(pytester, server, mode, conftest):
    pytester.makeconftest(conftest)
    result = pytester.runpytest_subprocess(*mode, *_args(server, "--xp-smtp-only-on-failure"))
    assert result.ret != 0
    (message,) = server.messages
    assert message["Subject"].endswith("Run did not start")
    assert "broken" in message.get_body(("plain",)).get_content()


def test_collection_error_is_emailed(pytester, server, mode):
    pytester.makepyfile("import does_not_exist\n")
    pytester.runpytest_subprocess(*mode, *_args(server))
    (message,) = server.messages
    assert "[FAIL]" in message["Subject"]


def test_unreachable_server_keeps_result(pytester, mode):
    pytester.makepyfile("def test_ok():\n    assert True\n")
    result = pytester.runpytest_subprocess(
        *mode, "-W", "error", "--xp-smtp-server=127.0.0.1", "--xp-smtp-port=1", "--xp-smtp-to=a@b.c")
    assert result.ret == 0
    result.stderr.fnmatch_lines(["*email not sent*"])


def _settings(port, **extra):
    return smtp.SmtpSettings("127.0.0.1", port, "ci@example.com", ["qa@example.com"], [], **extra)


def test_password_is_not_sent_unencrypted(server):
    summary = ReportSummary("T", "UAT", "PASS")
    with pytest.raises(RuntimeError, match="unencrypted"):
        smtp.send(summary, _settings(server.server_address[1], user="u", password="p4ss"))
    assert not server.messages


def test_login_after_starttls(monkeypatch):
    calls = []

    class Fake:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def ehlo_or_helo_if_needed(self): pass
        def has_extn(self, name): return True
        def starttls(self, context): calls.append("starttls")
        def login(self, user, password): calls.append("login")
        def send_message(self, message):
            calls.append("send")
            return {}

    monkeypatch.setattr(smtp.smtplib, "SMTP", Fake)
    smtp.send(ReportSummary("T", "UAT", "PASS"), _settings(25, user="u", password="p4ss"))
    assert calls == ["starttls", "login", "send"]


def test_custom_subject_keeps_unknown_placeholders():
    summary = ReportSummary("T", "UAT", "PASS", {"total": 3})
    assert smtp.format_subject(summary, "{title}: {total} {oops} {x.y}") == "T: 3 {oops} {x.y}"


def test_attachment_name():
    when = datetime(2026, 12, 29, 14, 30, 5)
    default = ReportSummary("Automated Test Execution Report", "UAT", "PASS")
    assert smtp.attachment_name(default, when) == "UAT_test_execution_report-2026-12-29_14-30-05.html"
    custom = ReportSummary("Nightly / Smoke", "QA", "PASS")
    assert smtp.attachment_name(custom, when) == "QA_Nightly_Smoke-2026-12-29_14-30-05.html"


@pytest.mark.parametrize("option", ["--xp-smtp-port", "--xp-smtp-on"])
@pytest.mark.parametrize("password", ["S3cret-Pw", "a\\b'Cd"], ids=["mixed-case", "escaped-by-repr"])
def test_rejected_option_does_not_leak_password(pytester, monkeypatch, option, password):
    monkeypatch.setenv("XP_SMTP_PASSWORD", password)
    pytester.makepyfile("def test_ok():\n    assert True\n")
    result = pytester.runpytest_subprocess(
        "--xp-smtp-server=127.0.0.1", "--xp-smtp-to=a@b.c", f"{option}={password}")
    assert result.ret == 0
    output = f"{result.stdout.str()}\n{result.stderr.str()}".lower()
    assert "email not sent" in output
    assert password.lower() not in output
    assert repr(password).lower()[1:-1] not in output


def test_warnings_are_masked(monkeypatch, capsys):
    monkeypatch.setenv("XP_SMTP_PASSWORD", "S3cret-Pw")
    plugin._warn("rejected value S3cret-Pw")
    assert capsys.readouterr().err.strip() == "pytest-xp-html: rejected value ****"


def test_falls_back_to_helo(server):
    server.helo_only = True
    smtp.send(ReportSummary("T", "UAT", "PASS"), _settings(server.server_address[1]))
    assert len(server.messages) == 1


def test_startup_report_uses_ini_title(pytester):
    pytester.makeini("[pytest]\nxp_report_title = Nightly Run\n")
    pytester.makeconftest("raise RuntimeError('broken')")
    report = pytester.path / "report.html"
    assert pytester.runpytest_subprocess(f"--xp-html={report}").ret != 0
    assert "<h1>Nightly Run - WARN</h1>" in report.read_text(encoding="utf-8")