"""RL-129: reprocess a saved receipt from its archived original."""

import io
import json
from pathlib import Path

import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

from receipt_reader.database import get_receipt, initialize_database, list_receipt_sources, save_receipt
from receipt_reader.jobs import ORIGIN_REPROCESS, _set_job_stage, get_receipt_job
from receipt_reader.models import ReceiptExtraction, ReceiptItem
from receipt_reader.reprocess import (
    ReprocessError,
    compare_with_saved,
    reprocess_target_id,
    reprocess_unavailable_reason,
    start_reprocess_job,
)


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (240, 480), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def _receipt(total: float = 13.36, name: str = "Dog food") -> ReceiptExtraction:
    return ReceiptExtraction(
        store_name="Rockler",
        transaction_date="2026-10-29",
        currency="USD",
        items=[
            ReceiptItem(
                name=name,
                category="Uncategorized",
                quantity=1,
                unit_price=12.34,
                discount=None,
                line_total=12.34,
            )
        ],
        subtotal=12.34,
        tax=round(total - 12.34, 2),
        total=total,
        confidence=0.95,
        notes=[],
    )


def _saved_with_original(data_dir: Path) -> int:
    database = data_dir / "receipts.db"
    initialize_database(database)
    return save_receipt(
        database,
        _receipt(),
        image_sha256="old-prepared-hash",
        source_files=[{"filename": "IMG_0001.PNG", "media_type": "image/png", "data": _png()}],
        source_archive_dir=data_dir / "receipt_sources",
    )


def test_reprocess_job_reads_the_archived_original_and_remembers_the_receipt(tmp_path) -> None:
    receipt_id = _saved_with_original(tmp_path)
    database = tmp_path / "receipts.db"

    job_id, created = start_reprocess_job(
        database, receipt_id, language="en", source_archive_dir=tmp_path / "receipt_sources"
    )

    job = get_receipt_job(database, job_id)
    assert created
    assert job["origin"] == ORIGIN_REPROCESS
    assert job["page_count"] == 1
    assert reprocess_target_id(job) == receipt_id
    # The saved record is untouched until the user updates it.
    assert get_receipt(database, receipt_id)["total"] == 13.36


def test_receipt_without_saved_original_cannot_be_reprocessed(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    initialize_database(database)
    receipt_id = save_receipt(database, _receipt())

    with pytest.raises(ReprocessError, match="No original photo"):
        start_reprocess_job(database, receipt_id, language="en", source_archive_dir=tmp_path / "receipt_sources")


def test_missing_or_damaged_original_blocks_reprocess(tmp_path) -> None:
    receipt_id = _saved_with_original(tmp_path)
    archive = tmp_path / "receipt_sources"
    sources = list_receipt_sources(tmp_path / "receipts.db", receipt_id, source_archive_dir=archive)
    assert reprocess_unavailable_reason(sources) is None

    stored = next(archive.rglob(sources[0]["stored_filename"]))
    stored.write_bytes(b"changed")
    sources = list_receipt_sources(tmp_path / "receipts.db", receipt_id, source_archive_dir=archive)
    assert "integrity" in reprocess_unavailable_reason(sources)

    stored.unlink()
    sources = list_receipt_sources(tmp_path / "receipts.db", receipt_id, source_archive_dir=archive)
    assert "missing" in reprocess_unavailable_reason(sources)


def test_reprocess_target_ignores_other_jobs() -> None:
    assert reprocess_target_id(None) is None
    assert reprocess_target_id({"origin": "upload", "origin_path": "5"}) is None
    assert reprocess_target_id({"origin": ORIGIN_REPROCESS, "origin_path": "bad"}) is None
    assert reprocess_target_id({"origin": ORIGIN_REPROCESS, "origin_path": "12"}) == 12


def test_compare_with_saved_lists_only_real_differences(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    initialize_database(database)
    saved = get_receipt(database, save_receipt(database, _receipt()))

    assert compare_with_saved(saved, _receipt()) == []

    changes = compare_with_saved(saved, _receipt(total=14.00, name="Dog chow"))
    whats = [change["What"] for change in changes]
    assert "Tax" in whats and "Total" in whats
    assert "Item only in saved" in whats
    assert "Item only in new reading" in whats
    total = next(change for change in changes if change["What"] == "Total")
    assert total == {"What": "Total", "Saved": "$13.36", "New reading": "$14.00"}


def test_reprocess_review_updates_only_its_saved_receipt(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("RECEIPT_DATA_DIR", str(tmp_path))
    receipt_id = _saved_with_original(tmp_path)
    database = tmp_path / "receipts.db"
    job_id, _ = start_reprocess_job(
        database, receipt_id, language="en", source_archive_dir=tmp_path / "receipt_sources"
    )
    new_reading = _receipt(total=14.00)
    _set_job_stage(
        database,
        job_id,
        status="review",
        stage="Review",
        message="ready",
        # A different prepared-image hash than the saved one: the review must
        # still update this receipt, never save a second copy.
        result={
            "receipt": new_reading.model_dump(),
            "image_hash": "new-prepared-hash",
            "extraction_method": "local-paddleocr",
        },
    )

    app = AppTest.from_file(Path(__file__).parents[1] / "app.py", default_timeout=30)
    app.query_params["job"] = job_id
    app.run()

    assert not app.exception
    assert any(f"Reprocessing RL-{receipt_id:06d}" in info.value for info in app.info)
    assert not any(button.label == "Verify and save receipt" for button in app.button)
    update_button = next(button for button in app.button if button.label == "Update saved receipt")
    assert not update_button.disabled
    update_button.click().run()

    assert not app.exception
    saved = get_receipt(database, receipt_id)
    assert saved["total"] == 14.00
    assert any("Reprocessed from its saved original" in note for note in saved["notes"])
    assert get_receipt_job(database, job_id)["status"] == "finished"
    assert get_receipt(database, receipt_id + 1) is None
    assert any(f"Updated RL-{receipt_id:06d}" in message.value for message in app.success)


def test_saved_receipts_offers_reprocess_only_with_an_original(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("RECEIPT_DATA_DIR", str(tmp_path))
    _saved_with_original(tmp_path)

    app = AppTest.from_file(Path(__file__).parents[1] / "app.py", default_timeout=30).run()

    button = next(button for button in app.button if button.label == "Reprocess this receipt")
    assert not button.disabled


def test_test_report_of_a_reprocess_review_names_the_saved_receipt(tmp_path, monkeypatch) -> None:
    """RL-130: the report of a reprocess review uses the RL number, not the job id."""

    monkeypatch.setenv("RECEIPT_DATA_DIR", str(tmp_path))
    receipt_id = _saved_with_original(tmp_path)
    database = tmp_path / "receipts.db"
    job_id, _ = start_reprocess_job(
        database, receipt_id, language="en", source_archive_dir=tmp_path / "receipt_sources"
    )
    _set_job_stage(
        database,
        job_id,
        status="review",
        stage="Review",
        message="ready",
        result={
            "receipt": _receipt().model_dump(),
            "image_hash": "new-prepared-hash",
            "extraction_method": "local-paddleocr",
        },
    )

    app = AppTest.from_file(Path(__file__).parents[1] / "app.py", default_timeout=30)
    app.query_params["job"] = job_id
    app.session_state["test_report_folder"] = str(tmp_path / "reports")
    app.run()
    next(b for b in app.sidebar.button if b.label == "Save test report").click().run()

    assert not app.exception
    last = app.session_state["last_test_report"]
    assert last["stem"].endswith(f"-Scan-Rockler-2026-10-29-RL-{receipt_id:06d}")
    data = json.loads((Path(last["folder"]) / f"{last['stem']}.json").read_text(encoding="utf-8"))
    assert data["receipt"]["reference"] == f"RL-{receipt_id:06d}"
    review = data["sections"][0]["data"]
    assert review["Reprocessing saved receipt"] == f"RL-{receipt_id:06d}"
