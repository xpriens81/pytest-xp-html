import html
from collections import defaultdict
from typing import Dict, List, Tuple

_HEX_COLORS = {
    "GREEN": ("#16a34a", "#ffffff"),
    "RED": ("#dc2626", "#ffffff"),
    "AMBER": ("#d97706", "#ffffff"),
    "DARK": ("#1A2904", "#ffffff"),
}

_STATUS_CELL_STYLE = {
    "PASS": "color:#006100;font-weight:bold;background-color:#C6EFCE;",
    "FAIL": "color:#9C0006;font-weight:bold;background-color:#FFC7CE;",
    "WARN": "color:#9C6500;font-weight:bold;background-color:#FFEB9C;",
    "INFO": "color:#1F4E79;font-weight:bold;background-color:#DDEBF7;",
}

_STATUS_TEXT_HEX = {
    "PASS": "#15803d",
    "FAIL": "#b91c1c",
    "WARN": "#b45309",
    "INFO": "#1d4ed8",
}

_COUNT_LABELS = (("PASS", "Passed"), ("FAIL", "Failed"), ("WARN", "Warnings"), ("INFO", "Skipped"))
_PILL_COLORS = {
    "PASS": ("#C6EFCE", "#006100"),
    "FAIL": ("#FFC7CE", "#9C0006"),
    "WARN": ("#FFEB9C", "#9C6500"),
    "INFO": ("#DDEBF7", "#1F4E79"),
}
_SEVERITY = {"PASS": 0, "INFO": 1, "WARN": 2, "FAIL": 3}
DEFAULT_TITLE = "Automated Test Execution Report"


def count_tests(results: List[dict]) -> Dict[str, int]:
    """Counts tests, not rows: a test with several rows takes its worst status."""
    worst: Dict[object, str] = {}
    for index, r in enumerate(results):
        key = r.get("nodeid") or index
        if _SEVERITY[r["status"]] >= _SEVERITY[worst.get(key, "PASS")]:
            worst[key] = r["status"]
    statuses = list(worst.values())
    counts = {"total": len(statuses)}
    for status, label in _COUNT_LABELS:
        counts[label.lower()] = statuses.count(status)
    return counts


def _render_counts(results: List[dict]) -> str:
    counts = count_tests(results)
    pills = [("#e2e8f0", "#0f172a", f"Total: {counts['total']}")]
    for status, label in _COUNT_LABELS:
        background, color = _PILL_COLORS[status]
        pills.append((background, color, f"{label}: {counts[label.lower()]}"))
    # Outlook desktop ignores rounded corners and shows these as coloured labels.
    return " ".join(
        f'<span style="display:inline-block;background-color:{background};color:{color};'
        f'border-radius:12px;padding:3px 12px;margin:2px 4px 2px 0;font-weight:bold;">'
        f'&nbsp;{text}&nbsp;</span>'
        for background, color, text in pills
    )


def overall_status(results: List[dict]) -> str:
    return _overall_badge([r["status"] for r in results])[0]


def _render_status_cell(status: str, url: str) -> str:
    safe_status = html.escape(status)
    clean_url = (url or "").strip()
    if clean_url.startswith(("http://", "https://")):
        safe_url = html.escape(clean_url, quote=True)
        color_hex = _STATUS_TEXT_HEX.get(status, "#0f172a")
        return (
            f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer" '
            f'title="{safe_url}" style="color:{color_hex};font-weight:bold;text-decoration:underline;">'
            f'{safe_status}</a>'
        )
    return safe_status


def _format_duration(seconds: float) -> str:
    if seconds >= 60:
        mins = round(seconds / 60, 1)
        return f"{mins:g}Min"
    return f"{seconds:g}sec"


def _overall_badge(statuses: List[str]) -> Tuple[str, str, str]:
    if "FAIL" in statuses:
        return "FAIL", "RED", "badge-red"
    nothing_ran = all(s == "INFO" for s in statuses)  # also true when empty
    if "WARN" in statuses or nothing_ran:
        return "WARN", "AMBER", "badge-amber"
    return "PASS", "GREEN", "badge-green"

def _mod_banner_badge(statuses: List[str]) -> Tuple[str, str, str]:
    if "FAIL" in statuses:
        return "FAIL", "RED", "badge-dark"
    if "WARN" in statuses:
        return "WARN", "AMBER", "badge-dark"
    return "PASS", "GREEN", "badge-dark"


def _group_results(results: List[dict]) -> Dict[str, Dict[str, List[dict]]]:
    modules: Dict[str, Dict[str, List[dict]]] = defaultdict(lambda: defaultdict(list))
    for r in results:
        modules[r["module"]][r["area"]].append(r)
    return modules


def _render_desc_cell(desc: str) -> str:
    lines = desc.splitlines()
    if len(lines) <= 1:
        return html.escape(desc)
    escaped_lines = [html.escape(lines[0])] + [
        f'<span style="color:#475569;font-size:12px;">{html.escape(line)}</span>'
        for line in lines[1:]
    ]
    return "<br/>".join(escaped_lines)


def _render_comment_cell(comment: str) -> str:
    lines = []
    for line in comment.splitlines():
        if line.startswith("TraceLog: "):
            path = html.escape(line[len("TraceLog: "):])
            lines.append(f"<strong>TraceLog:</strong> <em>{path}</em>")
        else:
            lines.append(html.escape(line))
    return "<br/>".join(lines)


def render_wize_html(
    results: List[dict], total_duration: float, env_name: str, notice: str = "",
    title: str = DEFAULT_TITLE,
) -> str:
    modules = _group_results(results)
    all_statuses = [r["status"] for r in results]
    overall_result, color_word, badge_cls = _overall_badge(all_statuses)
    total_time_str = _format_duration(total_duration)

    module_sections: List[str] = []
    for mod_name, areas in modules.items():
        mod_tests = [t for area_list in areas.values() for t in area_list]
        mod_time_str = _format_duration(sum(t["duration"] for t in mod_tests))
        _, _, mod_banner_cls = _mod_banner_badge([t["status"] for t in mod_tests])

        rows_html: List[str] = []
        for area_name, tests in areas.items():
            span = len(tests)
            area_tc_counter = 0
            for idx, t in enumerate(tests):
                tc_val = t.get("tc")
                if not tc_val:
                    area_tc_counter += 1
                    tc_val = f"TC{area_tc_counter:03d}"
                area_td = (
                    f'<td rowspan="{span}" class="area-cell">{html.escape(area_name)}</td>'
                    if idx == 0 else ""
                )
                status_cls = f"status-{t['status'].lower()}"
                status_html = _render_status_cell(t["status"], t.get("url", ""))
                rows_html.append(f"""
                <tr>
                  {area_td}
                  <td class="tc-cell">{html.escape(tc_val)}</td>
                  <td>{_render_desc_cell(t['description'])}</td>
                  <td class="time-cell">{t['duration']}sec</td>
                  <td class="status-cell {status_cls}">{status_html}</td>
                  <td>{_render_comment_cell(t['comments'])}</td>
                </tr>
                """)

        banner_text = f"{html.escape(mod_name)} - Execution Status - {mod_time_str}"
        module_sections.append(f"""
        <div class="module-block">
          <div class="module-bar {mod_banner_cls}">{banner_text}</div>
          <table class="xp-table">
            <thead>
              <tr>
                <th style="width:12%">Area</th>
                <th style="width:9%">TC Name</th>
                <th style="width:31%">Desc</th>
                <th style="width:10%">ExecTime</th>
                <th style="width:9%">Status</th>
                <th style="width:29%">Comments</th>
              </tr>
            </thead>
            <tbody>
              {''.join(rows_html)}
            </tbody>
          </table>
          <div class="module-bar {mod_banner_cls}">{banner_text}</div>
        </div>
        """)

    empty_msg = f"<p>{html.escape(notice) or 'No test results recorded. No tests were run.'}</p>"
    body_sections = "".join(module_sections) if module_sections else empty_msg

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{html.escape(title)} - {overall_result}</title>
<style>
  body {{ font-family: Arial, Helvetica, sans-serif; background: #f4f6f9; color: #1e293b; margin: 0; padding: 24px; }}
  .report-header {{ background: #E0D7CA; border: 1px solid #cbd5e1; border-radius: 6px; padding: 16px 20px; margin-bottom: 24px; }}
  .report-header h1 {{ margin: 0 0 8px 0; font-size: 20px; color: #0f172a; }}
  .meta-bar {{ font-size: 14px; color: #334155; }}
  .badge-green {{ background: #16a34a; color: #ffffff; }}
  .badge-red {{ background: #dc2626; color: #ffffff; }}
  .badge-amber {{ background: #d97706; color: #ffffff; }}
  .badge-dark {{ background: #1A2904; color: #ffffff; }}
  .status-pill {{ padding: 2px 10px; border-radius: 4px; font-weight: bold; }}
  .module-block {{ margin-bottom: 28px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); border-radius: 8px; overflow: hidden; }}
  .module-bar {{ padding: 10px 14px; font-weight: bold; font-size: 14px; }}
  .xp-table {{ width: 100%; border-collapse: collapse; background: #ffffff; }}
  .xp-table th {{ background: #e2e8f0; color: #0f172a; font-size: 13px; text-align: left; padding: 9px 10px; border: 1px solid #cbd5e1; }}
  .xp-table td {{ font-size: 13px; padding: 8px 10px; border: 1px solid #cbd5e1; vertical-align: middle; }}
  .area-cell {{ background: #f8fafc; font-weight: bold; text-align: center; }}
  .tc-cell, .time-cell, .status-cell {{ text-align: center; }}
  .status-pass {{ color: #006100; font-weight: bold; background: #C6EFCE; }}
  .status-fail {{ color: #9C0006; font-weight: bold; background: #FFC7CE; }}
  .status-info {{ color: #1F4E79; font-weight: bold; background: #DDEBF7; }}
  .status-warn {{ color: #9C6500; font-weight: bold; background: #FFEB9C; }}
</style>
</head>
<body>
  <div class="report-header">
    <h1>{html.escape(title)} - {overall_result}</h1>
    <div class="meta-bar">
      Environment: <strong>{html.escape(env_name)}</strong> &nbsp;|&nbsp;
      Overall Execution Time: <strong>{total_time_str}</strong> &nbsp;|&nbsp;
      Overall Status: <span class="status-pill {badge_cls}">{color_word}</span>
    </div>
    <div class="meta-bar" style="margin-top:8px;">{_render_counts(results)}</div>
  </div>
  {body_sections}
</body>
</html>"""


def render_wize_email(
    results: List[dict], total_duration: float, env_name: str, notice: str = "",
    title: str = DEFAULT_TITLE,
) -> str:
    """Outlook & Gmail compatible inline-CSS HTML email table layout."""
    modules = _group_results(results)
    total_time_str = _format_duration(total_duration)

    module_tables: List[str] = []
    for mod_name, areas in modules.items():
        mod_tests = [t for area_list in areas.values() for t in area_list]
        mod_time_str = _format_duration(sum(t["duration"] for t in mod_tests))
        _, mod_color_word, _ = _overall_badge([t["status"] for t in mod_tests])
        bar_bg, bar_fg = _HEX_COLORS[mod_color_word]
        bar_mod_bg, _ = _HEX_COLORS["DARK"]

        rows_html: List[str] = []
        for area_name, tests in areas.items():
            span = len(tests)
            area_tc_counter = 0
            for idx, t in enumerate(tests):
                tc_val = t.get("tc")
                if not tc_val:
                    area_tc_counter += 1
                    tc_val = f"TC{area_tc_counter:03d}"
                area_td = (
                    f'<td rowspan="{span}" align="center" bgcolor="#f8fafc" '
                    f'style="border:1px solid #cbd5e1;padding:8px;font-weight:bold;font-size:13px;">'
                    f'{html.escape(area_name)}</td>'
                    if idx == 0 else ""
                )
                st_style = _STATUS_CELL_STYLE.get(t["status"], "")
                status_html = _render_status_cell(t["status"], t.get("url", ""))
                rows_html.append(f"""
                <tr>
                  {area_td}
                  <td align="center" style="border:1px solid #cbd5e1;padding:8px;font-size:13px;">{html.escape(tc_val)}</td>
                  <td style="border:1px solid #cbd5e1;padding:8px;font-size:13px;">{_render_desc_cell(t['description'])}</td>
                  <td align="center" style="border:1px solid #cbd5e1;padding:8px;font-size:13px;">{t['duration']}sec</td>
                  <td align="center" style="border:1px solid #cbd5e1;padding:8px;font-size:13px;{st_style}">{status_html}</td>
                  <td style="border:1px solid #cbd5e1;padding:8px;font-size:13px;">{_render_comment_cell(t['comments'])}</td>
                </tr>
                """)

        banner_text = f"{html.escape(mod_name)} - Execution Status - {mod_time_str}"
        module_tables.append(f"""
        <table width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:separate;border-spacing:0;border-radius:8px;overflow:hidden;margin-bottom:24px;background-color:#ffffff;">
          <tr>
            <td colspan="6" bgcolor="{bar_mod_bg}" style="background-color:{bar_mod_bg};color:{bar_fg};padding:10px 14px;font-weight:bold;font-size:14px;border:1px solid {bar_mod_bg};border-radius:7px 7px 0 0;">
              {banner_text}
            </td>
          </tr>
          <tr bgcolor="#e2e8f0" style="background-color:#e2e8f0;color:#0f172a;font-size:13px;">
            <th width="12%" align="left" style="border:1px solid #cbd5e1;padding:9px 10px;">Area</th>
            <th width="9%" align="center" style="border:1px solid #cbd5e1;padding:9px 10px;">TC Name</th>
            <th width="31%" align="left" style="border:1px solid #cbd5e1;padding:9px 10px;">Desc</th>
            <th width="10%" align="center" style="border:1px solid #cbd5e1;padding:9px 10px;">ExecTime</th>
            <th width="9%" align="center" style="border:1px solid #cbd5e1;padding:9px 10px;">Status</th>
            <th width="29%" align="left" style="border:1px solid #cbd5e1;padding:9px 10px;">Comments</th>
          </tr>
          {''.join(rows_html)}
          <tr>
            <td colspan="6" bgcolor="{bar_mod_bg}" style="background-color:{bar_mod_bg};color:{bar_fg};padding:10px 14px;font-weight:bold;font-size:14px;border:1px solid {bar_mod_bg};border-radius:0 0 7px 7px;">
              {banner_text}
            </td>
          </tr>
        </table>
        """)

    empty_msg = f"<p>{html.escape(notice) or 'No test results recorded. No tests were run.'}</p>"
    body_content = "".join(module_tables) if module_tables else empty_msg

    return _email_page(results, total_time_str, env_name, title, body_content)


def _email_page(
    results: List[dict], total_time_str: str, env_name: str, title: str,
    body_content: str, did_not_start: bool = False,
) -> str:
    overall_result, color_word, _ = _overall_badge([r["status"] for r in results])
    pill_bg, pill_fg = _HEX_COLORS[color_word]
    timing = "" if did_not_start else f"Overall Execution Time: <strong>{total_time_str}</strong> &nbsp;|&nbsp;"
    counts = "" if did_not_start else f'<div style="font-size:14px;margin-top:8px;">{_render_counts(results)}</div>'
    return f"""<!DOCTYPE html>
<html>
<body bgcolor="#f4f6f9" style="margin:0;padding:20px;background-color:#f4f6f9;font-family:Arial,Helvetica,sans-serif;color:#1e293b;">
  <table width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:960px;margin:0 auto;">
    <tr>
      <td bgcolor="#ffffff" style="background-color:#E0D7CA;border:1px solid #cbd5e1;border-radius:8px;padding:16px 20px;">
        <h2 style="margin:0 0 8px 0;font-size:19px;color:#0f172a;">{html.escape(title)} - {overall_result}</h2>
        <div style="font-size:14px;color:#334155;">
          Environment: <strong>{html.escape(env_name)}</strong> &nbsp;|&nbsp;
          {timing}
          Overall Status: <span style="background-color:{pill_bg};color:{pill_fg};padding:2px 10px;font-weight:bold;">{color_word}</span>
        </div>
        {counts}
      </td>
    </tr>
    <tr><td height="20"></td></tr>
    <tr>
      <td>
        {body_content}
      </td>
    </tr>
  </table>
</body>
</html>"""

def render_email_summary(
    results: List[dict], total_duration: float, env_name: str, notice: str = "",
    title: str = DEFAULT_TITLE,
) -> Tuple[str, str]:
    """Header-only email body as (html, plain text). A notice means the run did not start."""
    total_time_str = _format_duration(total_duration)
    status = overall_status(results)
    lines = [f"{title} - {status}", f"Environment: {env_name}"]
    if notice:
        lines.append(notice)
    else:
        counts = count_tests(results)
        lines.append(f"Overall Execution Time: {total_time_str}")
        lines.append(" | ".join(f"{name.capitalize()}: {value}" for name, value in counts.items()))
    lines.append("The full report is attached.")
    paragraphs = "".join(f"<p>{html.escape(line)}</p>" for line in ([notice] if notice else []) + lines[-1:])
    body = _email_page(results, total_time_str, env_name, title, paragraphs, did_not_start=bool(notice))
    return body, "\n".join(lines) + "\n"
