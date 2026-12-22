"""One-click standardized test reports (RL-130).

A test report is a record of what one TalliUpper page showed and which
settings produced it. The same facts are written twice with one standard
name: an ``.html`` file people can read, share or print to PDF, and a
``.json`` file that can be compared between runs.

Names look like ``TR-2026-12-16-1011-Scan-Walmart-2026-12-15-RL-000120-RL-128``
and files go into one folder per month, so a File Explorer listing sorts by
when the test was run.

Receipt text goes through the same masking as the OCR diagnostic export
(card brands, issuers, last four, approval codes, phone numbers). Photos are
never included, only their file names and the start of their SHA-256.
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from importlib.metadata import PackageNotFoundError, version as package_version
from pathlib import Path
from typing import Any

from .ocr_diagnostic import (
    _CARD,
    _CARD_LAST_FOUR,
    _MASKED_CARD,
    mask_payment_brands,
    redact_text,
)
from .user_settings import _date_part, _merchant_part

REPORT_SCHEMA = "talliupper-test-report/1"

RESULT_CHOICES = ("Not judged", "Pass", "Fail", "Note")

# Short, file-name-safe names for each main tab.
TAB_SHORT_NAMES = {
    "Scan or enter": "Scan",
    "Saved receipts": "Saved",
    "Expense totals": "Expenses",
    "Item insights": "Insights",
    "Export center": "Export",
    "Learn the pipeline": "Learn",
    "Update": "Update",
}

_TICKET = re.compile(r"^\s*([A-Za-z]{1,10})\s*-?\s*(\d{1,6})\s*$")


def default_test_report_folder() -> Path:
    """Documents\\TalliUpper Test Reports in the user's home folder."""

    return Path.home() / "Documents" / "TalliUpper Test Reports"


def month_folder(base_folder: str | Path, created_at: datetime) -> Path:
    """``<base>\\YYYY-MM``: one folder per month."""

    return Path(base_folder).expanduser() / created_at.strftime("%Y-%m")


def normalize_ticket(value: str | None) -> str | None:
    """``rl 128`` and ``RL-128`` both become ``RL-128``; other text is cleaned."""

    text = str(value or "").strip()
    if not text:
        return None
    match = _TICKET.match(text)
    if match:
        return f"{match.group(1).upper()}-{int(match.group(2))}"
    cleaned = re.sub(r"[^A-Za-z0-9-]+", "-", text).strip("-")
    return cleaned[:30] or None


def hide_home_folder(value: str) -> str:
    """Show the user's home folder as ``~`` so reports don't carry the account name."""

    home = str(Path.home())
    if home and home not in ("/", "\\"):
        value = value.replace(home, "~")
    return value


@dataclass
class ReportSection:
    """One block of the report: facts (label/value pairs), a table, or lines of text."""

    title: str
    kind: str  # "facts", "table" or "lines"
    data: Any
    masked: bool = True


@dataclass
class TestReport:
    __test__ = False  # Not a pytest test class.

    created_at: datetime
    tab: str
    ticket: str | None = None
    result: str = RESULT_CHOICES[0]
    note: str = ""
    store_name: str | None = None
    receipt_date: str | None = None
    # RL-000120 when the receipt is saved, else "job-1a2b3c4d" for a review.
    reference: str | None = None
    parameters: dict[str, dict[str, Any]] = field(default_factory=dict)
    sections: list[ReportSection] = field(default_factory=list)

    @property
    def tab_short_name(self) -> str:
        return TAB_SHORT_NAMES.get(self.tab) or (
            re.sub(r"[^A-Za-z0-9]+", "", self.tab)[:20] or "Page"
        )


def report_stem(report: TestReport) -> str:
    """``TR-<date>-<time>-<Tab>[-<Store>-<ReceiptDate>][-<RL#/job>][-<Ticket>]``."""

    parts = ["TR", report.created_at.strftime("%Y-%m-%d-%H%M"), report.tab_short_name]
    if report.store_name:
        parts.append(_merchant_part(report.store_name))
        parts.append(_date_part(report.receipt_date) or "undated")
    if report.reference:
        reference = re.sub(r"[^A-Za-z0-9-]+", "-", report.reference).strip("-")
        if reference:
            parts.append(reference)
    ticket = normalize_ticket(report.ticket)
    if ticket:
        parts.append(ticket)
    return "-".join(parts)


# ---------------------------------------------------------------------------
# Parameters: the versions and settings a run used.


def _run(args: Sequence[str], cwd: Path) -> str | None:
    try:
        completed = subprocess.run(
            list(args),
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def app_version_info(project_dir: str | Path) -> dict[str, Any]:
    """Git commit, branch and local changes; an installed copy without git says so."""

    project = Path(project_dir)
    info: dict[str, Any] = {}
    commit = _run(["git", "rev-parse", "--short=7", "HEAD"], project)
    if commit:
        info["Git commit"] = commit
        info["Git branch"] = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], project) or "unknown"
        info["Git tag"] = _run(["git", "describe", "--tags", "--always"], project) or commit
        status = _run(["git", "status", "--porcelain", "--untracked-files=no"], project)
        info["Local code changes"] = "yes" if status else "no"
        info["Commit date"] = _run(["git", "log", "-1", "--format=%cI"], project) or "unknown"
    else:
        info["Git commit"] = "not available (installed copy or git missing)"
    try:
        installed = (project / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        installed = ""
    if installed:
        info["Installed version"] = installed.splitlines()[0][:40]
    return info


def package_versions(names: Sequence[str]) -> dict[str, str]:
    versions: dict[str, str] = {}
    for name in names:
        try:
            versions[name] = package_version(name)
        except PackageNotFoundError:
            versions[name] = "not installed"
    return versions


def environment_info() -> dict[str, Any]:
    return {
        "Python": platform.python_version(),
        "Operating system": platform.platform(terse=True),
        "Computer": "Windows" if os.name == "nt" else sys.platform,
    }


def device_from_user_agent(user_agent: str | None) -> str:
    """A plain device label from the browser's User-Agent header."""

    agent = str(user_agent or "")
    lowered = agent.casefold()
    if not agent:
        return "unknown"
    if "iphone" in lowered:
        device = "iPhone"
    elif "ipad" in lowered:
        device = "iPad"
    elif "android" in lowered:
        device = "Android"
    elif "windows" in lowered:
        device = "Windows PC"
    elif "macintosh" in lowered or "mac os" in lowered:
        device = "Mac"
    elif "linux" in lowered:
        device = "Linux"
    else:
        device = "other"
    if "edg/" in lowered:
        browser = "Edge"
    elif "crios" in lowered or ("chrome/" in lowered and "chromium" not in lowered):
        browser = "Chrome"
    elif "fxios" in lowered or "firefox/" in lowered:
        browser = "Firefox"
    elif "safari/" in lowered:
        browser = "Safari"
    else:
        browser = "browser"
    return f"{device} ({browser})"


# ---------------------------------------------------------------------------
# Masking and plain values.


def _plain(value: Any) -> Any:
    """JSON-safe copy of a value (numbers stay numbers, NaN becomes None)."""

    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return None if value != value else round(value, 6)
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    try:
        return float(value)  # Decimal, numpy numbers
    except (TypeError, ValueError):
        return str(value)


# Columns that hold codes rather than receipt text; masking would hide UPCs.
_UNMASKED_KEYS = {"upc / sku", "product_code", "product code", "photo sha-256", "sha256"}


def mask_field(value: str) -> str:
    """Masking for parsed fields (item names, stores, categories).

    Card brands, issuers and card numbers are replaced, as in the OCR
    diagnostic. The broader free-text masking is not used here because it
    also hides ordinary item words such as "Rewards" or "Member price".
    """

    text = mask_payment_brands(value)
    text = _MASKED_CARD.sub("[REDACTED CARD]", text)
    text = _CARD_LAST_FOUR.sub(lambda match: f"{match.group(1)} [REDACTED]", text)
    text = _CARD.sub("[REDACTED NUMBER]", text)
    return hide_home_folder(text)


def _mask(value: Any, key: str | None = None, *, free_text: bool = False) -> Any:
    if isinstance(value, str):
        if key and key.casefold() in _UNMASKED_KEYS:
            return value
        return hide_home_folder(redact_text(value)) if free_text else mask_field(value)
    if isinstance(value, Mapping):
        return {str(k): _mask(item, str(k), free_text=free_text) for k, item in value.items()}
    if isinstance(value, list):
        return [_mask(item, key, free_text=free_text) for item in value]
    return value


def _section_data(section: ReportSection) -> Any:
    data = _plain(section.data)
    if not section.masked:
        return data
    # "lines" hold reader notes and logs: free text gets the full masking.
    return _mask(data, free_text=section.kind == "lines")


def table_rows(frame: Any) -> list[dict[str, Any]]:
    """Rows from a pandas DataFrame or a list of mappings."""

    if frame is None:
        return []
    to_dict = getattr(frame, "to_dict", None)
    if callable(to_dict):
        try:
            return [dict(row) for row in to_dict(orient="records")]
        except TypeError:
            pass
    return [dict(row) for row in frame]


# ---------------------------------------------------------------------------
# Output.


def build_report_data(report: TestReport) -> dict[str, Any]:
    return {
        "schema": REPORT_SCHEMA,
        "file_name": report_stem(report),
        "created_at": report.created_at.isoformat(timespec="seconds"),
        "tab": report.tab,
        "ticket": normalize_ticket(report.ticket),
        "result": report.result,
        "note": hide_home_folder(redact_text(report.note)) if report.note else "",
        "receipt": {
            "store": mask_field(report.store_name) if report.store_name else None,
            "date": report.receipt_date,
            "reference": report.reference,
        },
        "parameters": {
            group: {
                label: (hide_home_folder(value) if isinstance(value, str) else _plain(value))
                for label, value in values.items()
            }
            for group, values in report.parameters.items()
        },
        "sections": [
            {"title": section.title, "kind": section.kind, "data": _section_data(section)}
            for section in report.sections
        ],
    }


def build_report_json(report: TestReport) -> str:
    return json.dumps(build_report_data(report), indent=2, ensure_ascii=False)


_PLAIN_NUMBER_KEYS = {"#", "qty", "quantity", "units entered", "item rows", "item rows entered",
    "printed item count", "unused ocr lines", "bytes", "purchases shown", "rows suggested",
    "lines sent", "rows added to review", "seconds", "confidence"}


def _cell(value: Any, key: str | None = None) -> str:
    if value is None or value == "":
        return "—" if value is None else ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        if key and key.casefold() in _PLAIN_NUMBER_KEYS:
            return f"{value:g}"
        return f"{value:,.2f}" if abs(value) < 1e12 else str(value)
    if isinstance(value, (list, tuple)):
        return ", ".join(_cell(item) for item in value)
    if isinstance(value, Mapping):
        return "; ".join(f"{k}: {_cell(v, str(k))}" for k, v in value.items())
    return str(value)


def _facts_html(values: Mapping[str, Any]) -> str:
    rows = "".join(
        f"<tr><th>{escape(str(label))}</th><td>{escape(_cell(value, str(label)))}</td></tr>"
        for label, value in values.items()
    )
    return f'<table class="facts">{rows}</table>'


def _table_html(rows: Sequence[Mapping[str, Any]]) -> str:
    if not rows:
        return '<p class="muted">No rows.</p>'
    columns: list[str] = []
    for row in rows:
        for column in row:
            if column not in columns:
                columns.append(column)
    head = "".join(f"<th>{escape(str(column))}</th>" for column in columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(_cell(row.get(column), str(column)))}</td>" for column in columns) + "</tr>"
        for row in rows
    )
    return f'<table class="grid"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _lines_html(lines: Sequence[Any]) -> str:
    if not lines:
        return '<p class="muted">None.</p>'
    return "<ul>" + "".join(f"<li>{escape(_cell(line))}</li>" for line in lines) + "</ul>"


_STYLE = """
body{font-family:Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#111827;margin:24px;max-width:1100px}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:22px 0 6px;border-bottom:2px solid #d6e0e8;padding-bottom:3px}
h3{font-size:14px;margin:14px 0 4px}.muted{color:#6b7280}.file{font-family:Consolas,monospace;font-size:12px;color:#374151}
table{border-collapse:collapse;width:100%;margin:4px 0 10px;font-size:13px}
th,td{border:1px solid #c7d2dc;padding:4px 6px;text-align:left;vertical-align:top;overflow-wrap:anywhere}
.facts th{width:32%;background:#f3f6f9;font-weight:600}.grid th{background:#edf3f8}
.result{display:inline-block;padding:2px 10px;border-radius:10px;font-weight:700;background:#e5e7eb}
.result.Pass{background:#d1fae5;color:#065f46}.result.Fail{background:#fee2e2;color:#991b1b}.result.Note{background:#fef3c7;color:#92400e}
.params{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:0 18px}
footer{margin-top:24px;font-size:11px;color:#6b7280}
@media print{@page{margin:10mm}body{margin:0;max-width:none}h2{break-after:avoid}tr{break-inside:avoid}}
"""


def build_report_html(report: TestReport) -> str:
    data = build_report_data(report)
    stem = data["file_name"]
    receipt = data["receipt"]
    summary = {
        "Saved": data["created_at"],
        "Page (tab)": report.tab,
        "Jira ticket": data["ticket"] or "—",
        "Store": receipt["store"] or "—",
        "Receipt date": receipt["date"] or "—",
        "Receipt / job": receipt["reference"] or "—",
    }
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape(stem)}</title><style>{_STYLE}</style></head><body>",
        "<h1>TalliUpper test report</h1>",
        f'<div class="file">{escape(stem)}</div>',
        f'<p>Result: <span class="result {escape(report.result.split()[0])}">'
        f"{escape(report.result)}</span></p>",
    ]
    if data["note"]:
        parts.append(f"<p><strong>Note:</strong> {escape(data['note'])}</p>")
    parts.append(_facts_html(summary))
    for section in data["sections"]:
        parts.append(f"<h2>{escape(section['title'])}</h2>")
        if section["kind"] == "facts":
            parts.append(_facts_html(section["data"] or {}))
        elif section["kind"] == "table":
            parts.append(_table_html(section["data"] or []))
        else:
            parts.append(_lines_html(section["data"] or []))
    parts.append("<h2>Parameters used</h2><div class=\"params\">")
    for group, values in data["parameters"].items():
        parts.append(f"<div><h3>{escape(group)}</h3>{_facts_html(values)}</div>")
    parts.append("</div>")
    parts.append(
        "<footer>Payment details and phone numbers are masked. Receipt photos are "
        "not included; only their file names and a short fingerprint. "
        f"Machine-readable copy: {escape(stem)}.json</footer>"
    )
    embedded = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    parts.append(f'<script type="application/json" id="talliupper-report">{embedded}</script>')
    parts.append("</body></html>")
    return "\n".join(parts)


def _free_stem(folder: Path, stem: str) -> str:
    candidate = stem
    counter = 2
    while (folder / f"{candidate}.html").exists() or (folder / f"{candidate}.json").exists():
        candidate = f"{stem}-{counter}"
        counter += 1
    return candidate


@dataclass(frozen=True)
class SavedReport:
    stem: str
    html_path: Path
    json_path: Path
    html: str
    json_text: str


def save_report(base_folder: str | Path, report: TestReport) -> SavedReport:
    """Write the ``.html`` and ``.json`` pair into ``<base>\\YYYY-MM``.

    Nothing is overwritten: a second report in the same minute gets ``-2``.
    """

    folder = month_folder(base_folder, report.created_at)
    folder.mkdir(parents=True, exist_ok=True)
    stem = _free_stem(folder, report_stem(report))
    data = build_report_data(report)
    data["file_name"] = stem
    html = build_report_html(report).replace(report_stem(report), stem)
    json_text = json.dumps(data, indent=2, ensure_ascii=False)
    html_path = folder / f"{stem}.html"
    json_path = folder / f"{stem}.json"
    with open(html_path, "x", encoding="utf-8") as handle:
        handle.write(html)
    with open(json_path, "x", encoding="utf-8") as handle:
        handle.write(json_text)
    return SavedReport(stem, html_path, json_path, html, json_text)
