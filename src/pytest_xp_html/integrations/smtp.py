"""Send the report by email using only the standard library."""
import re
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import List, Optional

from ..renderer import DEFAULT_TITLE
from . import ReportSummary

DEFAULT_SUBJECT = (
    "[{env}] - [{status}] - {title} - Total: {total} | Failed: {failed} | "
    "Passed: {passed} | Warnings: {warnings} | Skipped: {skipped}"
)
NOT_STARTED_SUBJECT = "[{env}] - [{status}] - {title} - Run did not start"
TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class SmtpSettings:
    server: str
    port: int
    sender: str
    to: List[str]
    cc: List[str]
    user: str = ""
    password: str = ""
    subject: str = ""
    only_on_failure: bool = False


def split_addresses(value: Optional[str]) -> List[str]:
    return [a.strip() for a in re.split(r"[,;]", value or "") if a.strip()]


def format_subject(summary: ReportSummary, template: str = "") -> str:
    if summary.did_not_start:
        template = NOT_STARTED_SUBJECT  # there are no counts to show
    values = {"env": summary.env_name, "status": summary.status, "title": summary.title}
    values.update({name: str(count) for name, count in summary.counts.items()})
    # Not str.format: unknown placeholders stay as written and nothing can raise.
    text = re.sub(
        r"\{(\w+)\}",
        lambda m: values.get(m.group(1), m.group(0)),
        template or DEFAULT_SUBJECT,
    )
    return " ".join(text.split())  # no line breaks in a header


def _safe_name(text: str) -> str:
    """Keeps letters, digits, dots and hyphens, so the name is valid on any system."""
    return re.sub(r"[^\w.-]+", "_", text).strip("._-")[:60]


def attachment_name(summary: ReportSummary, now: Optional[datetime] = None) -> str:
    title = "" if summary.title == DEFAULT_TITLE else _safe_name(summary.title)
    name = "_".join(filter(None, (_safe_name(summary.env_name), title or "test_execution_report")))
    return f"{name}-{now or datetime.now():%Y-%m-%d_%H-%M-%S}.html"


def build_message(summary: ReportSummary, settings: SmtpSettings) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = format_subject(summary, settings.subject)
    message["From"] = settings.sender
    message["To"] = ", ".join(settings.to)
    if settings.cc:
        message["Cc"] = ", ".join(settings.cc)
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=settings.sender.rpartition("@")[2].strip(">") or "localhost")
    message.set_content(summary.body_text)
    message.add_alternative(summary.body_html, subtype="html")
    message.add_attachment(summary.report_html, subtype="html", filename=attachment_name(summary))
    return message


def send(summary: ReportSummary, settings: SmtpSettings) -> List[str]:
    """Sends the report and returns any recipients the server refused."""
    message = build_message(summary, settings)
    context = ssl.create_default_context()
    if settings.port == 465:
        client = smtplib.SMTP_SSL(settings.server, settings.port, timeout=TIMEOUT_SECONDS, context=context)
        encrypted = True
    else:
        client = smtplib.SMTP(settings.server, settings.port, timeout=TIMEOUT_SECONDS)
        encrypted = False
    with client:
        client.ehlo_or_helo_if_needed()
        if not encrypted and client.has_extn("starttls"):
            client.starttls(context=context)
            client.ehlo_or_helo_if_needed()
            encrypted = True
        if settings.user and settings.password:
            if not encrypted:
                raise RuntimeError("Refusing to send the password over an unencrypted connection")
            client.login(settings.user, settings.password)
        return list(client.send_message(message))