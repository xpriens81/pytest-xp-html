# AGENTS.md — Developer & AI Agent Guidelines for `pytest-xp-html`

## Project Overview
`pytest-xp-html` is a zero-external-dependency `pytest` plugin (registered via the `pytest11` entry point) that generates structured, color-coded HTML reports and inline-CSS HTML email summaries grouped by `Module` and `Area`.

## Repository Layout
- `pyproject.toml`: Package metadata, `hatchling` build config, `[project.urls]`, and `pytest11` entry point (`xp_html = "pytest_xp_html.plugin"`).
- `src/pytest_xp_html/__init__.py`: Package version string.
- `src/pytest_xp_html/plugin.py`: CLI flags (`--xp-html`, `--xp-email`, `--xp-env`), `pytest.ini` options (`xp_env`, `xp_env_var`), environment resolution, 3-tier folder inference, `xp_info` fixture, and `XPReportCollector` hooks.
- `src/pytest_xp_html/renderer.py`: Dual HTML renderers (`render_wize_html` for browser, `render_wize_email` for email clients).
- `src/pytest_xp_html/integrations/`: delivery channels. `__init__.py` holds `ReportSummary`; `smtp.py` sends email.
- `tests/test_smtp.py`: SMTP tests against a fake server.
- `tests/test_xp_html.py`: Self-test suite verifying plugin behavior, environment resolution, folder inference, and `xp_info` hooks using `pytester`.
- `tests/test_xp_html_file.py`: Structural DOM and 6-column table geometry tests (including `rowspan` alignment and inline-CSS email compliance) plus visual sample report generation.

## Architectural Rules & Constraints
1. **Zero Runtime Dependencies:** Do not add third-party dependencies beyond `pytest>=7.0.0`. Keep HTML generation pure Python (`html.escape` + string templates).
2. **Email Client Compatibility:** `render_wize_email` must use pure `<table>` elements, `bgcolor` attributes, and inline `style` strings. Never use `<script>`, `<style>` classes, flexbox, or CSS grid in the email renderer. For rounded corners in email tables, use `border-collapse: separate; border-spacing: 0;` with explicit `border-radius` on outer `<table>` and top/bottom banner `<td>` cells.
3. **XSS & URL Safety:**
   - Always pass user-supplied strings (`module`, `area`, `tc`, `description`, `comments`, `env_name`, `url`) through `html.escape(...)` before interpolating into HTML.
   - Only render `Status` as an `<a href="...">` hyperlink when `xp_info.url` starts with `http://` or `https://`; ignore empty or non-HTTP(S) values.
4. **Pytest Hook Lifecycle:**
   - Capture test outcomes in `pytest_runtest_makereport` (`hookwrapper=True`) so both `item` metadata (`markers`, `path`/`fspath`, `callspec`, `_xp_ctx`) and `report` outcomes (`when`, `outcome`, `duration`, `longrepr`) are accessible together.
   - Only record terminal phases: `when == "call"`, `when == "setup"` when `failed` or `skipped`, and `when == "teardown"` when `failed`.
   - Under `pytest-xdist`, the collector is registered on workers and the controller. Workers attach each row to `report.xp_row`; `pytest_runtest_logreport` collects rows; only the controller (no `config.workerinput`) sorts them and writes files. `pytest-xdist` stays optional.
5. **TC Auto-Numbering Contract:** Auto-generated `TC` IDs (`TC001`, `TC002`, ...) reset to `TC001` at the start of every `(module, area)` group and increment sequentially for each test execution row in that area unless explicitly provided via `@pytest.mark.xp(tc=...)` or `xp_info.tc`. `plugin.py` assigns them on the controller after sorting by collection order; `renderer.py` keeps the same fallback.
6. **6-Column Table Geometry:** Every module table must maintain a strict 6-column grid (`Area`, `TC Name`, `Desc`, `ExecTime`, `Status`, `Comments`) where consecutive rows in the same `Area` merge vertically using `<td rowspan="N">`.

7. **Playwright Traces:** Never import Playwright. On the teardown report, read `playwright_trace` user properties (fallback: `trace*.zip` in the `output_path` fixture folder), pass them as `report.xp_traces`, and append `TraceLog: <path>` lines (rendered with a bold label and italic path) to `FAIL` rows only. Paths are relative to the invocation folder. No copying, uploading or linking. Comments render newlines as `<br/>`, after escaping.

8. **Pytester Runs:** Use `pytester.runpytest_subprocess()`. In-process runs fail when `pytest-playwright` 0.10.0 is installed (`nested soft assertion scopes are not supported`).

9. **Statuses:** `PASS`, `FAIL`, `WARN` (from `xp_info.warn`), `INFO` (skipped, including xfail). Totals count tests, not rows. Never show `PASS` when nothing ran (`WARN`), on collection errors, or on an exit code other than 0 or 5 (`FAIL`).

10. **Secrets:** Every new output field must pass through `masking.mask_text`. Mask secret parameters before formatting or truncating. Masking is best effort.
11. **Startup Failures:** `pytest_load_initial_conftests` writes a `WARN` notice to the report paths first, so stale reports never survive an early failure.

12. **Integrations:** Each takes a `ReportSummary`, uses only the standard library, never changes the test result, prints masked errors, and is called only by the controller. Secrets come from environment variables only.

## Running Tests & Building
```bash
python -m pip install -e .
python -m pytest
python -m build
twine check dist/*
```