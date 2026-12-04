"""RL-90: remembered choices and Store-Date-Time receipt copies."""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from receipt_reader.user_settings import (
    DEFAULT_SETTINGS,
    load_settings,
    named_copy_stem,
    printed_receipt_time,
    save_named_copies,
    save_setting,
)


def test_settings_default_when_missing_or_damaged(tmp_path: Path) -> None:
    assert load_settings(tmp_path) == DEFAULT_SETTINGS
    (tmp_path / "settings.json").write_text("{not json", encoding="utf-8")
    assert load_settings(tmp_path) == DEFAULT_SETTINGS
    (tmp_path / "settings.json").write_text(
        json.dumps({"save_original_files": "yes", "local_llm_auto_run": True}),
        encoding="utf-8",
    )
    settings = load_settings(tmp_path)
    assert settings["save_original_files"] is False  # wrong type ignored
    assert settings["local_llm_auto_run"] is True


def test_save_setting_keeps_other_settings(tmp_path: Path) -> None:
    save_setting(tmp_path, "save_original_files", True)
    save_setting(tmp_path, "named_copy_folder", "D:/Receipts")
    settings = load_settings(tmp_path)
    assert settings["save_original_files"] is True
    assert settings["named_copy_folder"] == "D:/Receipts"
    with pytest.raises(KeyError):
        save_setting(tmp_path, "api_key", "secret")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-11-16 12:17:57 PM", "1217"),
        ("11/16/26 7:05pm  TOTAL 12.17", "1905"),
        ("10/29/2026 12:05 AM", "0005"),
        ("TIME 14:32", "1432"),
        ("SUBTOTAL 12.17\nTOTAL 13.20", None),
        ("REF 99:99 then 08:15", "0815"),
        ("", None),
        (None, None),
    ],
)
def test_printed_receipt_time(text, expected) -> None:
    assert printed_receipt_time(text) == expected


def test_named_copy_stem() -> None:
    assert (
        named_copy_stem("Petco", "2026-11-16", "1217") == "Petco-2026-11-16-1217"
    )
    assert named_copy_stem("Camera Exchange", "2026-10-05", None) == (
        "CameraExchange-2026-10-05"
    )
    assert named_copy_stem("H-E-B", "2026-11-01", "0930") == "H-E-B-2026-11-01-0930"
    assert named_copy_stem('Lowe\'s <Home>/"Store"', "2026-11-01", None) == (
        "LowesHomeStore-2026-11-01"
    )
    assert named_copy_stem("", None, "1200") == "Receipt-undated"


def test_named_copies_never_overwrite(tmp_path: Path) -> None:
    folder = tmp_path / "TalliUpper Receipts"
    source = [{"filename": "IMG_0001.JPG", "data": b"photo"}]
    first = save_named_copies(
        folder, source, store_name="Petco", transaction_date="2026-11-16",
        printed_time="1217",
    )
    second = save_named_copies(
        folder, source, store_name="Petco", transaction_date="2026-11-16",
        printed_time="1217",
    )
    assert [path.name for path in first] == ["Petco-2026-11-16-1217.jpg"]
    assert [path.name for path in second] == ["Petco-2026-11-16-1217-2.jpg"]
    assert first[0].read_bytes() == b"photo"


def test_named_copies_number_pages(tmp_path: Path) -> None:
    written = save_named_copies(
        tmp_path,
        [
            {"filename": "page1.png", "data": b"one"},
            {"filename": "page2.png", "data": b"two"},
        ],
        store_name="Rockler",
        transaction_date="2026-10-29",
    )
    assert [path.name for path in written] == [
        "Rockler-2026-10-29-page1.png",
        "Rockler-2026-10-29-page2.png",
    ]


def test_remembered_save_choice_writes_named_copy_and_scan_next(
    tmp_path: Path, monkeypatch
) -> None:
    from receipt_reader.models import ReceiptExtraction, ReceiptItem

    data_dir = tmp_path / "data"
    copies = tmp_path / "My Receipts"
    save_setting(data_dir, "save_original_files", True)
    save_setting(data_dir, "named_copy_folder", str(copies))
    monkeypatch.setenv("RECEIPT_DATA_DIR", str(data_dir))
    app = AppTest.from_file(
        Path(__file__).parents[1] / "app.py", default_timeout=30
    ).run()
    assert app.session_state["save_original_files"] is True

    receipt = ReceiptExtraction(
        store_name="Petco",
        transaction_date="2026-11-16",
        currency="USD",
        items=[
            ReceiptItem(
                name="Dog food", quantity=1, unit_price=14.49,
                discount=None, line_total=14.49, tax_marker="T",
            )
        ],
        subtotal=14.49,
        tax=0.0,
        total=14.49,
        confidence=0.9,
        notes=[],
    )
    sample = Path(__file__).parents[1] / "sample_data" / "sample_receipt.png"
    app.session_state["active_receipt"] = receipt.model_dump()
    app.session_state["receipt_version"] = 1
    app.session_state["active_image_hash"] = None
    app.session_state["active_method"] = "local-paddleocr"
    app.session_state["ocr_text"] = "PETCO\n2026-11-16 12:17:57 PM"
    app.session_state["active_source_files"] = [
        {"data": sample.read_bytes(), "filename": sample.name,
         "media_type": "image/png"}
    ]
    app.run()

    original_box = next(
        box for box in app.checkbox
        if box.label == "Save a local copy of the original receipt files"
    )
    assert original_box.value is True
    next(
        button for button in app.button
        if button.label == "Verify and save receipt"
    ).click().run()

    assert not app.exception
    named = copies / "Petco-2026-11-16-1217.png"
    assert named.read_bytes() == sample.read_bytes()
    assert any("Petco-2026-11-16-1217.png" in c.value for c in app.caption)

    next(
        button for button in app.button if button.label == "Scan next receipt"
    ).click().run()
    assert not app.exception
    assert "active_receipt" not in app.session_state
    assert "last_named_copy_note" not in app.session_state


def test_sidebar_toggle_is_remembered(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("RECEIPT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(
        Path(__file__).parents[1] / "app.py", default_timeout=30
    ).run()
    next(
        toggle for toggle in app.sidebar.toggle
        if toggle.label.startswith("Auto-run local AI")
    ).set_value(True).run()
    assert not app.exception
    assert load_settings(tmp_path)["local_llm_auto_run"] is True
