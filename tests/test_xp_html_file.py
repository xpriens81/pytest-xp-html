from pathlib import Path
from html.parser import HTMLParser
import pytest

pytest_plugins = ["pytester"]


class _TableStructureParser(HTMLParser):
    """Parses nested HTML tables and verifies 6-column grid integrity across rowspan/colspan cells."""

    def __init__(self) -> None:
        super().__init__()
        self.tables = []
        self._table_stack = []
        self._in_cell = False
        self._cell_text = []
        self._cell_attrs = {}

    def handle_starttag(self, tag: str, attrs: list) -> None:
        attr_dict = dict(attrs)
        if tag == "table":
            table_rows = []
            self.tables.append(table_rows)
            self._table_stack.append({"rows": table_rows, "current_cells": []})
        elif tag == "tr" and self._table_stack:
            self._table_stack[-1]["current_cells"] = []
        elif tag in ("th", "td") and self._table_stack:
            self._in_cell = True
            self._cell_text = []
            self._cell_attrs = attr_dict

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("th", "td") and self._in_cell:
            self._in_cell = False
            if self._table_stack:
                self._table_stack[-1]["current_cells"].append({
                    "tag": tag,
                    "text": "".join(self._cell_text).strip(),
                    "rowspan": int(self._cell_attrs.get("rowspan", 1)),
                    "colspan": int(self._cell_attrs.get("colspan", 1)),
                    "attrs": self._cell_attrs,
                })
        elif tag == "tr" and self._table_stack:
            cells = self._table_stack[-1]["current_cells"]
            if cells:
                self._table_stack[-1]["rows"].append(cells)
            self._table_stack[-1]["current_cells"] = []
        elif tag == "table" and self._table_stack:
            self._table_stack.pop()


def _assert_valid_6col_grid(rows: list) -> None:
    """Verifies every row resolves to exactly 6 logical columns after accounting for active rowspans."""
    active_rowspans = {}  # col_index -> remaining_rows
    for row_idx, cells in enumerate(rows):
        col = 0
        cell_iter = iter(cells)
        while col < 6:
            if active_rowspans.get(col, 0) > 0:
                active_rowspans[col] -= 1
                col += 1
            else:
                cell = next(cell_iter, None)
                assert cell is not None, f"Row {row_idx} has fewer than 6 columns: {cells}"
                span_cols = cell["colspan"]
                span_rows = cell["rowspan"]
                for c in range(col, col + span_cols):
                    if span_rows > 1:
                        active_rowspans[c] = span_rows - 1
                col += span_cols
        assert next(cell_iter, None) is None, f"Row {row_idx} exceeded 6 columns: {cells}"


def test_generated_browser_html_file_structure(pytester: pytest.Pytester) -> None:
    """Validates generated report.html DOM, 6-column table geometry, rowspan cells, and module banners."""
    pytester.makepyfile(
        test_suite="""
import pytest

@pytest.mark.parametrize("user", ["User1", "Admin"])
@pytest.mark.xp(module="UI", area="Auth", desc="Authenticating with {user}")
def test_ui_auth(user):
    assert True

@pytest.mark.xp(module="UI", area="SignIn", desc="SignIn with User3")
def test_ui_signin_fail(xp_info):
    xp_info.expect(expected=200, actual=401)
    assert 401 == 200

@pytest.mark.xp(module="API", area="Orders", desc="Create Order")
def test_api_order_warn(xp_info):
    xp_info.warn("Order created, but not verified")
"""
    )

    report_file = pytester.path / "report.html"
    result = pytester.runpytest_subprocess(f"--xp-html={report_file}", "--xp-env=UAT")
    assert result.ret == 1
    assert report_file.exists()

    raw_html = report_file.read_text(encoding="utf-8")
    assert raw_html.startswith("<!DOCTYPE html>")
    assert "</html>" in raw_html
    assert "Environment: <strong>UAT</strong>" in raw_html

    parser = _TableStructureParser()
    parser.feed(raw_html)
    assert len(parser.tables) == 2  # One table for UI, one table for API

    # Verify UI table: header + 2 Auth rows (rowspan=2) + 1 SignIn row (rowspan=1) = 4 rows
    ui_rows = parser.tables[0]
    assert [c["text"] for c in ui_rows[0]] == ["Area", "TC Name", "Desc", "ExecTime", "Status", "Comments"]
    assert len(ui_rows) == 4
    assert ui_rows[1][0]["text"] == "Auth"
    assert ui_rows[1][0]["rowspan"] == 2
    assert ui_rows[3][0]["text"] == "SignIn"
    assert ui_rows[3][0]["rowspan"] == 1
    _assert_valid_6col_grid(ui_rows)

    # Verify API table: header + 1 Orders row = 2 rows
    api_rows = parser.tables[1]
    assert [c["text"] for c in api_rows[0]] == ["Area", "TC Name", "Desc", "ExecTime", "Status", "Comments"]
    assert len(api_rows) == 2
    _assert_valid_6col_grid(api_rows)


def test_generated_email_html_file_compliance(pytester: pytest.Pytester) -> None:
    """Validates generated email.html uses pure inline-CSS tables with matching header/footer bars."""
    pytester.makepyfile(
        test_email_suite="""
import pytest

@pytest.mark.xp(module="Smoke", area="Health", desc="API Healthcheck")
def test_health():
    assert True
"""
    )

    email_file = pytester.path / "email.html"
    result = pytester.runpytest_subprocess(f"--xp-email={email_file}", "--xp-env=PROD")
    assert result.ret == 0
    assert email_file.exists()

    raw_email = email_file.read_text(encoding="utf-8")
    assert "<style" not in raw_email.lower()
    assert "<script" not in raw_email.lower()
    assert 'bgcolor="#f4f6f9"' in raw_email

    parser = _TableStructureParser()
    parser.feed(raw_email)
    # Outer layout table + 1 Smoke module table = 2 tables
    assert len(parser.tables) == 2

    smoke_table = parser.tables[1]
    # Top banner (colspan=6) + header row + 1 data row + bottom footer banner (colspan=6) = 4 rows
    assert len(smoke_table) == 4
    assert smoke_table[0][0]["colspan"] == 6
    assert "Smoke - Execution Status" in smoke_table[0][0]["text"]
    assert smoke_table[-1][0]["colspan"] == 6
    assert smoke_table[0][0]["text"] == smoke_table[-1][0]["text"]
    _assert_valid_6col_grid(smoke_table)


def test_empty_session_generates_valid_html_files(pytester: pytest.Pytester) -> None:
    """Validates that running with 0 collected tests still produces clean HTML and email files."""
    report_file = pytester.path / "empty_report.html"
    email_file = pytester.path / "empty_email.html"

    result = pytester.runpytest_subprocess(f"--xp-html={report_file}", f"--xp-email={email_file}")
    assert result.ret == 5  # pytest exit code 5 = no tests collected
    assert report_file.exists()
    assert email_file.exists()

    assert "No test results recorded." in report_file.read_text(encoding="utf-8")
    assert "No test results recorded." in email_file.read_text(encoding="utf-8")


def test_generate_visual_sample_reports(pytester: pytest.Pytester, request: pytest.FixtureRequest) -> None:
    """Runs a realistic showcase suite in an isolated pytester sandbox and writes reports/sample_*.html."""
    pytester.makepyfile(
        test_showcase="""
import pytest

@pytest.mark.parametrize("user", ["User1", "Admin"])
@pytest.mark.xp(module="UI", area="Auth", desc="Authenticating with {user}")
def test_ui_auth(user):
    assert True

@pytest.mark.xp(module="UI", area="SignIn", desc="SignIn with User3")
def test_ui_signin_fail(xp_info):
    xp_info.expect(expected=200, actual=401)
    assert 401 == 200

@pytest.mark.parametrize("side, msg", [
    ("BUY", "Order created, but not verified"),
    ("SELL", "Order created successfully"),
])
@pytest.mark.xp(module="UI", area="New Order", desc="Create New Order - {side}")
def test_ui_new_order(side, msg, xp_info):
    if side == "BUY":
        xp_info.warn(msg)
    else:
        xp_info.comment = msg

@pytest.mark.xp(module="API", area="Payments", desc="Process Refund API")
def test_api_refund():
    assert True
"""
    )

    project_root = Path(request.config.rootpath)
    out_dir = project_root / "reports"
    sample_html = out_dir / "sample_report.html"
    sample_email = out_dir / "sample_email.html"

    result = pytester.runpytest_subprocess(
        f"--xp-html={sample_html}",
        f"--xp-email={sample_email}",
        "--xp-env=UAT",
    )

    # The inner showcase suite intentionally includes 1 failure to demonstrate RED/FAIL styling
    assert result.ret == 1
    assert sample_html.exists()
    assert sample_email.exists()


def test_xp_info_url_hyperlink_in_status(pytester: pytest.Pytester) -> None:
    """Verifies xp_info.url renders Status as an anchor link when set, and plain text when omitted."""
    pytester.makepyfile(
        test_urls="""
import pytest

@pytest.mark.xp(module="UI", area="Checkout", desc="Checkout with URL")
def test_with_valid_url(xp_info):
    xp_info.url = "https://example.com"
    assert True

@pytest.mark.xp(module="API", area="Orders", desc="Failed Order API with URL")
def test_failed_with_url(xp_info):
    xp_info.url = "https://example.com"
    assert 500 == 200

@pytest.mark.xp(module="API", area="Orders", desc="Healthcheck without URL")
def test_without_url():
    assert True
"""
    )

    report_file = pytester.path / "url_report.html"
    email_file = pytester.path / "url_email.html"

    result = pytester.runpytest_subprocess(f"--xp-html={report_file}", f"--xp-email={email_file}")
    assert result.ret == 1

    for output_path in (report_file, email_file):
        content = output_path.read_text(encoding="utf-8")
        # Valid URLs turn PASS and FAIL into clickable links
        assert '<a href="https://example.com"' in content
        assert ">PASS</a>" in content
        assert '<a href="https://example.com"' in content
        assert ">FAIL</a>" in content
        # Exactly 2 links total (the 3rd test has no URL so it must stay plain text)
        assert content.count("<a href=") == 2