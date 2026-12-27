# pytest-xp-html

**A pytest HTML report plugin** for readable test reports and email-ready test summaries.

`pytest-xp-html` organizes test runs into clean, rounded, color-coded module tables (`GREEN` / `RED` / `AMBER`) with `rowspan`-grouped test areas, per-area auto-numbering (`TC001`, `TC002`, ...), parameterized descriptions, clickable status URLs, and Outlook/Gmail-compatible HTML email summaries—all with zero external runtime dependencies.

---

## Report Preview

<p align="center">
  <img src="https://github.com/xpriens81/pytest-xp-html/blob/main/assets/report-preview.png?raw=true" alt="pytest-xp-html Report Preview" width="760" />
</p>

<p align="center">
  <em>Color-coded module banners (<code>GREEN</code> / <code>RED</code> / <code>AMBER</code>), <code>rowspan</code>-grouped test areas, per-area <code>TC</code> numbering, <code>Expected vs. Got</code> diagnostics, and clickable <code>Status</code> URLs.</em>
</p>

---

## Features

- **Dual Standalone Outputs:** Generates both a standalone browser report (`--xp-html`) and an Outlook/Gmail-compatible inline-CSS email summary (`--xp-email`).
- **Color-Coded Module & Status Banners:** Automatically evaluates `PASS` (`GREEN`), `FAIL` (`RED`), and `WARN` (`AMBER`) across modules and individual test rows.
- **Rowspan Area Grouping & Per-Area TC Numbering:** Groups consecutive tests under the same `Area` vertically via `<td rowspan="N">` and auto-numbers `TC001, TC002...` resetting at the start of every `(Module, Area)` group.
- **Zero-Config Folder Inference:** Deduces `Module` and `Area` automatically from your `tests/` directory structure when `@pytest.mark.xp` is omitted.
- **Parameterized Descriptions & Smart Comments:** Interpolates `{param}` values from `@pytest.mark.parametrize`, extracts `Expected: X, Got: Y` automatically on assertion failures, and supports custom notes via the `xp_info` fixture.
- **Clickable Status URLs:** Turns `PASS`, `FAIL`, or `WARN` into a direct hyperlink whenever `xp_info.url` is provided.
- **Parallel Runs:** Works with `pytest-xdist` (`pytest -n 4`), with the same row order and `TC` numbers as a serial run. `pytest-xdist` is optional.
- **Automatic Environment Resolution:** Detects your target environment from CLI flags, `pytest.ini`, or standard CI/OS variables without redundant command-line arguments.

---

## Installation

```bash
pip install pytest-xp-html
```

---

## Quick Start

Generate a standalone browser HTML report, an email-ready HTML summary, or both:

```bash
pytest --xp-html=reports/report.html --xp-email=reports/email.html --xp-env=UAT
```

---

## Configuration (`pytest.ini` or `pyproject.toml`)

Avoid passing extra CLI flags on every run by linking your existing environment configuration in `pytest.ini` or `pyproject.toml`:

```ini
# pytest.ini
[pytest]
addopts = --xp-html=reports/report.html --xp-email=reports/email.html
xp_env_var = TARGET_ENV
```

### Environment Resolution Priority
1. `--xp-env=<value>` CLI flag
2. OS environment variable referenced by `xp_env_var` in `pytest.ini`
3. Static `xp_env` value in `pytest.ini`
4. Standard CI/OS variables (`TEST_ENV`, `APP_ENV`, `ENV`, `ENVIRONMENT`, `STAGE`, `TARGET_ENV`)
5. Default fallback: `QA`

---

## Usage Examples

### 1. Zero-Config Folder Inference
If you omit `@pytest.mark.xp`, `pytest-xp-html` deduces **Module** and **Area** automatically from your folder structure:

- `tests/ui/auth/test_login.py` → **Module:** `UI` | **Area:** `Auth`
- `tests/api/test_orders.py` → **Module:** `API` | **Area:** `Orders`
- `tests/test_smoke.py::test_healthcheck` → **Module:** `Smoke` | **Area:** `Healthcheck`

### 2. Parameterized Descriptions, Custom Comments & Hyperlinked Status URLs

```python
import pytest

# Parameterized description + automatic per-area TC001, TC002 numbering
@pytest.mark.parametrize("user", ["User1", "Admin"])
@pytest.mark.xp(module="UI", area="Auth", desc="Authenticating with {user}")
def test_ui_auth(user, xp_info):
    xp_info.url = "https://example.com"
    assert True

# Explicit Expected vs. Actual comment + clickable FAIL URL
@pytest.mark.xp(module="UI", area="SignIn", desc="SignIn with User3")
def test_signin_fail(xp_info):
    xp_info.url = "https://example.com"
    xp_info.expect(expected=200, actual=401)
    assert 401 == 200

# Soft warning (AMBER / WARN) with custom message
@pytest.mark.xp(module="API", area="Orders", desc="Create New Order")
def test_new_order_warn(xp_info):
    xp_info.url = "https://example.com"
    xp_info.warn("Order created, but not verified")
```

---

## Local Development & Building From Source

Clone the repository and install it in editable mode alongside the packaging tools:

```bash
git clone https://github.com/xpriens81/pytest-xp-html.git
cd pytest-xp-html

python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

python -m pip install --upgrade pip build twine
python -m pip install -e .
```

### Running the Test Suite
Run the full self-test and HTML/email DOM verification suites:

```bash
python -m pytest -v
```
This also automatically generates fresh preview files at `reports/sample_report.html` and `reports/sample_email.html` so you can inspect visual changes in your browser.

### Building Distribution Packages
Build the `.whl` and `.tar.gz` archives and validate package metadata:

```bash
python -m build
twine check dist/*
```

---

## Contributing

Contributions, bug reports, and feature requests are welcome!

1. **Fork & Branch:** Fork the repository and create a feature or fix branch (`git checkout -b feat/your-feature`).
2. **Follow Core Constraints:**
   - Keep zero external runtime dependencies beyond `pytest>=7.0.0`.
   - Escape all user-provided values with `html.escape(...)`.
   - Preserve Outlook/Gmail inline-CSS table compatibility in `render_wize_email`.
3. **Add Tests:** Add unit tests in `tests/test_xp_html.py` (plugin hooks/behavior) and structural DOM checks in `tests/test_xp_html_file.py` (HTML/email output).
4. **Use Conventional Commits:** Prefix commit messages with `feat:`, `fix:`, `docs:`, or `test:` so release changelogs generate cleanly.
5. **Open a Pull Request:** Ensure `python -m pytest -v` passes across all tests before submitting your PR.

---

## License

GNU General Public License v3.0 (GPL-3.0) — see the [LICENSE](LICENSE) file for details.