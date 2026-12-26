# pytest-xp-html

**XP-HTML:** Structured, developer-experience HTML & inline-CSS email reports for `pytest`.

`pytest-xp-html` organizes test runs into clean, color-coded module tables (`GREEN` / `RED` / `AMBER`) with `rowspan`-grouped test areas, per-area auto-numbering (`TC001`, `TC002`, ...), parameterized descriptions, clickable status URLs, and Outlook/Gmail-compatible HTML email summaries—all with zero external runtime dependencies.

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

* `tests/ui/auth/test_login.py` → **Module:** `UI` | **Area:** `Auth`
* `tests/api/test_orders.py` → **Module:** `API` | **Area:** `Orders`
* `tests/test_smoke.py::test_healthcheck` → **Module:** `Smoke` | **Area:** `Healthcheck`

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

## License

MIT
