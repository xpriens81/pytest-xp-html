# Changelog

All notable changes to `pytest-xp-html` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com),
and this project adheres to [Semantic Versioning](https://semver.org).

## [Unreleased]

## - 2026-12-26

### Added
- **Pytest Plugin & CLI Flags:** Registered `pytest11` entry point (`xp_html`) with `--xp-html`, `--xp-email`, and `--xp-env` options.
- **Structured HTML & Email Reports:** Dual zero-dependency renderers (`render_wize_html` for browsers and `render_wize_email` for Outlook/Gmail inline-CSS tables) with rounded corners and `GREEN` / `RED` / `AMBER` module banners.
- **Rowspan Area Grouping & Per-Area TC Numbering:** Automatically merges consecutive test rows sharing the same `Area` using `<td rowspan="N">` and resets `TC001, TC002...` numbering at the start of every `(Module, Area)` group.
- **3-Tier Folder Inference:** Deduces `Module` and `Area` automatically from `tests/<module>/<area>/*.py`, `tests/<module>/*.py`, or `tests/*.py` when `@pytest.mark.xp` omits them.
- **`xp_info` Runtime Fixture:** Added `xp_info.expect()`, `xp_info.warn()`, `xp_info.url` (turning `PASS` / `FAIL` / `WARN` badges into clickable HTTP/HTTPS links), and dynamic `desc` / `comment` / `area` / `tc` overrides.
- **Parameterized Description Formatting:** Added `{param}` interpolation from `@pytest.mark.parametrize` for `desc`, `area`, `module`, `tc`, and `comment`, plus automatic `Expected: X, Got: Y` parsing from `AssertionError` tracebacks.
- **Zero-Config Environment Resolution:** Added `xp_env` and `xp_env_var` INI keys alongside automatic fallback detection for `TEST_ENV`, `APP_ENV`, `ENV`, `ENVIRONMENT`, `STAGE`, and `TARGET_ENV`.
- **Self-Test & DOM Verification Suites:** Added `tests/test_xp_html.py` and `tests/test_xp_html_file.py` to validate plugin hooks, 6-column table geometry across `rowspan` groups, email inline-CSS compliance, and sample report generation.

[Unreleased]: https://github.com<your-github-username>/pytest-xp-html/compare/v0.1.0...HEAD
: https://github.com<your-github-username>/pytest-xp-html/releases/tag/v0.1.0
