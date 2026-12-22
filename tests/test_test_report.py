"""RL-130: standardized "Save test report" button."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from streamlit.testing.v1 import AppTest

from receipt_reader.models import ReceiptItem, blank_receipt
from receipt_reader.test_report import (
    ReportSection,
    TestReport,
    build_report_html,
    build_report_json,
    default_test_report_folder,
    device_from_user_agent,
    month_folder,
    normalize_ticket,
    report_stem,
    save_report,
)

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
CENTRAL = timezone(timedelta(hours=-6))


def make_report(**overrides) -> TestReport:
    values = dict(
        created_at=datetime(2026, 12, 16, 10, 11, 30, tzinfo=CENTRAL),
        tab="Scan or enter",
        ticket="rl 128",
        result="Pass",
        note="Looks right",
        store_name="Walmart",
        receipt_date="2026-12-15",
        reference="RL-000120",
        parameters={"Reading": {"Receipt language": "en"}},
        sections=[],
    )
    values.update(overrides)
    return TestReport(**values)


def test_report_name_is_standard_and_sorts_by_time() -> None:
    assert (
        report_stem(make_report())
        == "TR-2026-12-16-1011-Scan-Walmart-2026-12-15-RL-000120-RL-128"
    )


def test_report_name_leaves_out_parts_that_do_not_apply() -> None:
    report = make_report(
        tab="Export center", ticket="", store_name=None, receipt_date=None, reference=None
    )
    assert report_stem(report) == "TR-2026-12-16-1011-Export"


def test_undated_receipt_and_job_reference() -> None:
    report = make_report(
        store_name="H-E-B", receipt_date=None, reference="job-1a2b3c4d", ticket=None
    )
    assert report_stem(report) == "TR-2026-12-16-1011-Scan-H-E-B-undated-job-1a2b3c4d"


def test_ticket_is_normalized() -> None:
    assert normalize_ticket("RL-128") == "RL-128"
    assert normalize_ticket(" rl128 ") == "RL-128"
    assert normalize_ticket("rl 0128") == "RL-128"
    assert normalize_ticket("") is None
    assert normalize_ticket("retest / phone") == "retest-phone"


def test_reports_go_into_one_folder_per_month(tmp_path: Path) -> None:
    created = datetime(2026, 12, 16, 10, 11, tzinfo=CENTRAL)
    assert month_folder(tmp_path, created) == tmp_path / "2026-12"
    assert default_test_report_folder().parts[-2:] == ("Documents", "TalliUpper Test Reports")


def test_save_writes_matching_html_and_json_and_never_overwrites(tmp_path: Path) -> None:
    first = save_report(tmp_path, make_report())
    second = save_report(tmp_path, make_report())

    folder = tmp_path / "2026-12"
    assert first.html_path == folder / f"{first.stem}.html"
    assert first.json_path == folder / f"{first.stem}.json"
    assert second.stem == f"{first.stem}-2"
    assert second.html_path.exists() and second.json_path.exists()
    data = json.loads(second.json_path.read_text(encoding="utf-8"))
    assert data["file_name"] == second.stem
    assert second.stem in second.html_path.read_text(encoding="utf-8")


def test_receipt_text_is_masked_but_codes_and_amounts_stay(tmp_path: Path) -> None:
    report = make_report(
        sections=[
            ReportSection(
                "Items as reviewed",
                "table",
                [
                    {"Item": "Eggs", "UPC / SKU": "0078742012345", "Line total": 2.98},
                    {"Item": "VISA TEND", "UPC / SKU": "", "Line total": 21.65},
                    {"Item": "Rewards Member price", "UPC / SKU": "", "Line total": -1.0},
                ],
            ),
            ReportSection(
                "Reader notes",
                "lines",
                ["Paid with VISA ************1234", "Call 210-555-0123"],
            ),
        ]
    )
    data = json.loads(build_report_json(report))
    items = data["sections"][0]["data"]
    assert items[0] == {"Item": "Eggs", "UPC / SKU": "0078742012345", "Line total": 2.98}
    assert items[1]["Item"] == "CREDIT CARD TEND"
    # Ordinary item words are not mistaken for loyalty numbers.
    assert items[2]["Item"] == "Rewards Member price"
    assert "VISA" not in json.dumps(data)
    notes = " ".join(data["sections"][1]["data"])
    assert "VISA" not in notes and "1234" not in notes and "555-0123" not in notes
    html = build_report_html(report)
    assert "VISA" not in html and "555-0123" not in html


def test_home_folder_is_hidden(tmp_path: Path) -> None:
    home = str(Path.home())
    report = make_report(
        parameters={"Remembered settings": {"named_copy_folder": f"{home}/Receipts"}}
    )
    data = json.loads(build_report_json(report))
    assert data["parameters"]["Remembered settings"]["named_copy_folder"] == "~/Receipts"


def test_html_report_embeds_the_json_and_prints_cleanly() -> None:
    html = build_report_html(make_report(note="</script><b>x</b>"))
    assert html.startswith("<!DOCTYPE html>")
    assert '<script type="application/json" id="talliupper-report">' in html
    assert "</script><b>" not in html
    assert "@media print" in html
    assert "Parameters used" in html


def test_device_label_from_browser() -> None:
    iphone = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
    )
    edge = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
    )
    assert device_from_user_agent(iphone) == "iPhone (Safari)"
    assert device_from_user_agent(edge) == "Windows PC (Edge)"
    assert device_from_user_agent(None) == "unknown"


def _app(tmp_path: Path, monkeypatch) -> AppTest:
    monkeypatch.setenv("RECEIPT_DATA_DIR", str(tmp_path / "data"))
    app = AppTest.from_file(APP_PATH, default_timeout=60)
    app.session_state["test_report_folder"] = str(tmp_path / "reports")
    return app


def _open_tab(tmp_path: Path, monkeypatch, tab: str) -> AppTest:
    app = _app(tmp_path, monkeypatch)
    app.session_state["main_tab"] = tab
    return app.run()


def _save(app: AppTest) -> dict:
    button = next(b for b in app.sidebar.button if b.label == "Save test report")
    button.click().run()
    assert not app.exception, app.exception
    last = app.session_state["last_test_report"]
    path = Path(last["folder"]) / f"{last['stem']}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_button_saves_report_of_scan_review(tmp_path: Path, monkeypatch) -> None:
    app = _app(tmp_path, monkeypatch).run()
    receipt = blank_receipt()
    receipt.store_name = "Walmart"
    receipt.transaction_date = "2026-12-15"
    receipt.items = [
        ReceiptItem(name="Eggs", quantity=1, line_total=2.98, unit_price=None, discount=None),
        ReceiptItem(name="Onion", quantity=1, line_total=0.25, unit_price=None, discount=None),
    ]
    receipt.subtotal, receipt.tax, receipt.total = 3.23, 0.0, 3.23
    app.session_state["active_receipt"] = receipt.model_dump()
    app.session_state["active_image_hash"] = "abcdef0123456789"
    app.session_state["active_method"] = "local-ocr"
    app.session_state["receipt_version"] = 1
    app.session_state["ocr_text"] = "WALMART"
    app.session_state["test_report_ticket"] = "rl-128"
    app.run()
    assert not app.exception, app.exception

    data = _save(app)

    assert data["tab"] == "Scan or enter"
    assert data["ticket"] == "RL-128"
    assert data["file_name"].endswith("-Scan-Walmart-2026-12-15-RL-128")
    titles = [section["title"] for section in data["sections"]]
    assert titles[:3] == ["Review result", "Calculated vs printed amounts", "Items as reviewed"]
    result = data["sections"][0]["data"]
    assert result["Check result"] == "Amounts match"
    assert [row["Item"] for row in data["sections"][2]["data"]] == ["Eggs", "Onion"]
    assert data["parameters"]["Reading"]["Extraction method"] == "local-ocr"
    assert data["parameters"]["Reading"]["Second-opinion cutoff"] == "88%"
    assert data["parameters"]["Receipt source"]["Photo SHA-256"] == "abcdef012345"
    assert any(s.value.startswith("Saved TR-") for s in app.sidebar.success)
    assert {b.label for b in app.sidebar.get("download_button")} >= {
        "⬇ HTML",
        "⬇ JSON",
    }


def test_button_reports_the_open_tab(tmp_path: Path, monkeypatch) -> None:
    app = _app(tmp_path, monkeypatch)
    app.session_state["main_tab"] = "Export center"
    app.run()
    assert not app.exception, app.exception

    data = _save(app)

    assert data["tab"] == "Export center"
    assert "-Export" in data["file_name"]


def test_button_reports_saved_receipt_expenses_and_item_insights(
    tmp_path: Path, monkeypatch
) -> None:
    from receipt_reader.database import initialize_database, save_receipt

    database = tmp_path / "data" / "receipts.db"
    database.parent.mkdir(parents=True)
    initialize_database(database)
    receipt = blank_receipt()
    receipt.store_name = "H-E-B"
    receipt.transaction_date = "2026-12-14"
    receipt.items = [
        ReceiptItem(name="Eggs", quantity=1, line_total=2.98, unit_price=None, discount=None),
    ]
    receipt.subtotal, receipt.tax, receipt.total = 2.98, 0.0, 2.98
    receipt_id = save_receipt(database, receipt)

    app = _app(tmp_path, monkeypatch)
    app.session_state["main_tab"] = "Saved receipts"
    app.run()
    data = _save(app)
    assert data["tab"] == "Saved receipts"
    assert data["receipt"]["reference"] == f"RL-{receipt_id:06d}"
    assert data["file_name"].endswith(f"-Saved-H-E-B-2026-12-14-RL-{receipt_id:06d}")
    assert data["sections"][1]["data"][0]["Item"] == "Eggs"

    # RL-132: Streamlit 1.63's AppTest sends the tab value from the run before
    # on the next button click, so a tab picked through session_state snaps
    # back. A real browser sends the clicked tab, so open each tab in a fresh
    # AppTest (the saved receipt is on disk and carries over).
    app = _open_tab(tmp_path, monkeypatch, "Expense totals")
    data = _save(app)
    assert data["tab"] == "Expense totals"
    assert [section["title"] for section in data["sections"]] == ["Filters", "Expenses"]

    app = _open_tab(tmp_path, monkeypatch, "Item insights")
    next(t for t in app.text_input if t.label == "Search saved item names").set_value("egg").run()
    data = _save(app)
    assert data["tab"] == "Item insights"
    item = next(section for section in data["sections"] if section["title"] == "Item")
    assert item["data"]["Item"].casefold().startswith("egg")
    history = next(s for s in data["sections"] if s["title"] == "Price history")
    assert len(history["data"]) == 1
