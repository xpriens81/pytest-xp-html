"""Delivery integrations. Each one receives the same ReportSummary."""
from dataclasses import dataclass, field
from typing import Dict


@dataclass(frozen=True)
class ReportSummary:
    title: str
    env_name: str
    status: str  # PASS, FAIL or WARN
    counts: Dict[str, int] = field(default_factory=dict)  # total, failed, passed, warnings, skipped
    body_html: str = ""  # header only, inline CSS
    body_text: str = ""
    report_html: str = ""  # full report, sent as an attachment
    did_not_start: bool = False
