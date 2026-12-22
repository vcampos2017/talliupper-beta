"""Talli's Case Files folder pickup (RL-114)."""

from __future__ import annotations

import os
import sqlite3
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from receipt_reader.case_files import (
    ALREADY_SAVED_FOLDER,
    COULD_NOT_READ_FOLDER,
    READ_FOLDER,
    SETTLED_AGE_SECONDS,
    CaseFilesWatcher,
    add_files_to_case_files,
    case_files_counts,
    prepare_file_pages,
    scan_case_files,
)
from receipt_reader.database import initialize_database, save_receipt
from receipt_reader.image_utils import InvalidImageError, prepared_pages_hash
from receipt_reader.jobs import (
    ORIGIN_CASE_FILES,
    _set_job_stage,
    get_receipt_job,
    get_receipt_job_sources,
    initialize_receipt_jobs,
    list_unfinished_receipt_jobs,
)
from receipt_reader.models import ReceiptItem, blank_receipt
from receipt_reader.user_settings import DEFAULT_SETTINGS, default_case_files_folder


def receipt_png(label: str = "STORE 1.00") -> bytes:
    image = Image.new("RGB", (300, 400), "white")
    ImageDraw.Draw(image).text((20, 20), label, fill="black")
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def make_old(path: Path) -> None:
    """Pretend the file finished copying a while ago."""

    old = path.stat().st_mtime - SETTLED_AGE_SECONDS - 5
    os.utime(path, (old, old))


@pytest.fixture
def setup(tmp_path):
    database = tmp_path / "data" / "receipts.db"
    initialize_database(database)
    folder = tmp_path / "Case Files"
    submitted: list[str] = []

    def submit(_database, job_id):
        submitted.append(job_id)
        return True

    return database, folder, submitted, submit


def job_ids(database: Path) -> list[str]:
    with sqlite3.connect(database) as connection:
        return [row[0] for row in connection.execute("SELECT id FROM receipt_processing_jobs")]


def test_defaults_point_at_documents_case_files_folder() -> None:
    assert DEFAULT_SETTINGS["case_files_enabled"] is True
    assert DEFAULT_SETTINGS["case_files_folder"] == ""
    assert default_case_files_folder().parts[-2:] == ("Documents", "TalliUpper Case Files")


def test_new_receipt_is_queued_and_moved_to_read(setup) -> None:
    database, folder, submitted, submit = setup
    folder.mkdir()
    photo = folder / "walmart.png"
    photo.write_bytes(receipt_png())
    make_old(photo)

    result = scan_case_files(database, folder, submit=submit)

    assert result.queued == ["walmart.png"]
    assert not photo.exists()
    assert (folder / READ_FOLDER / "walmart.png").exists()
    assert len(submitted) == 1
    job = get_receipt_job(database, submitted[0])
    assert job["status"] == "queued"
    assert job["origin"] == ORIGIN_CASE_FILES
    assert job["origin_path"] == str(folder / READ_FOLDER / "walmart.png")
    sources = get_receipt_job_sources(database, submitted[0])
    assert sources[0]["filename"] == "walmart.png"
    assert sources[0]["data"] == receipt_png()
    assert case_files_counts(database) == {"reading": 1, "review": 0}


def test_folder_is_created_when_missing(setup) -> None:
    database, folder, _, submit = setup
    scan_case_files(database, folder, submit=submit)
    assert folder.is_dir()


def test_file_still_copying_waits_for_the_next_check(setup) -> None:
    database, folder, submitted, submit = setup
    folder.mkdir()
    photo = folder / "fresh.png"
    photo.write_bytes(receipt_png())
    seen: dict = {}

    first = scan_case_files(database, folder, seen=seen, submit=submit)
    assert first.still_copying == ["fresh.png"]
    assert photo.exists() and not submitted

    second = scan_case_files(database, folder, seen=seen, submit=submit)
    assert second.queued == ["fresh.png"]


def test_file_that_keeps_growing_is_not_read(setup) -> None:
    database, folder, submitted, submit = setup
    folder.mkdir()
    photo = folder / "growing.png"
    photo.write_bytes(b"partial")
    seen: dict = {}
    scan_case_files(database, folder, seen=seen, submit=submit)
    photo.write_bytes(b"partial plus more bytes")
    result = scan_case_files(database, folder, seen=seen, submit=submit)
    assert result.still_copying == ["growing.png"]
    assert not submitted


def test_unreadable_file_moves_to_could_not_read(setup) -> None:
    database, folder, submitted, submit = setup
    folder.mkdir()
    broken = folder / "broken.jpg"
    broken.write_bytes(b"not an image")
    make_old(broken)

    result = scan_case_files(database, folder, submit=submit)

    assert result.could_not_read == ["broken.jpg"]
    assert (folder / COULD_NOT_READ_FOLDER / "broken.jpg").exists()
    assert not submitted


def test_unsupported_and_hidden_files_and_subfolders_are_ignored(setup) -> None:
    database, folder, submitted, submit = setup
    (folder / READ_FOLDER).mkdir(parents=True)
    (folder / READ_FOLDER / "old.png").write_bytes(receipt_png())
    (folder / "notes.txt").write_text("hello")
    (folder / ".walmart.png.part").write_bytes(receipt_png())
    for path in folder.rglob("*"):
        if path.is_file():
            make_old(path)

    result = scan_case_files(database, folder, submit=submit)

    assert result.queued == [] and not submitted
    assert (folder / "notes.txt").exists()


def test_image_already_saved_is_not_read_again(setup) -> None:
    database, folder, submitted, submit = setup
    folder.mkdir()
    data = receipt_png()
    photo = folder / "again.png"
    photo.write_bytes(data)
    make_old(photo)
    saved = blank_receipt()
    saved.store_name, saved.transaction_date, saved.total = "Store", "2026-12-10", 1.0
    saved.items = [ReceiptItem(name="Item", quantity=1, line_total=1, unit_price=1, discount=None)]
    image_hash = prepared_pages_hash(prepare_file_pages(photo, data))
    save_receipt(database, saved, image_sha256=image_hash)

    result = scan_case_files(database, folder, submit=submit)

    assert result.already_saved == ["again.png"]
    assert (folder / ALREADY_SAVED_FOLDER / "again.png").exists()
    assert not submitted


def test_same_image_already_waiting_is_skipped(setup) -> None:
    database, folder, submitted, submit = setup
    folder.mkdir()
    first = folder / "first.png"
    first.write_bytes(receipt_png())
    make_old(first)
    scan_case_files(database, folder, submit=submit)
    _set_job_stage(database, submitted[0], status="review", stage="Waiting", message="", result={"receipt": {}})

    copy = folder / "copy of first.png"
    copy.write_bytes(receipt_png())
    make_old(copy)
    result = scan_case_files(database, folder, submit=submit)

    assert result.already_waiting == ["copy of first.png"]
    assert copy.exists()
    assert len(job_ids(database)) == 1
    unfinished = list_unfinished_receipt_jobs(database)
    assert unfinished[0]["origin"] == ORIGIN_CASE_FILES
    assert case_files_counts(database) == {"reading": 0, "review": 1}


def test_same_file_name_in_read_gets_a_new_name(setup) -> None:
    database, folder, _, submit = setup
    (folder / READ_FOLDER).mkdir(parents=True)
    (folder / READ_FOLDER / "receipt.png").write_bytes(b"older")
    photo = folder / "receipt.png"
    photo.write_bytes(receipt_png())
    make_old(photo)

    scan_case_files(database, folder, submit=submit)

    assert (folder / READ_FOLDER / "receipt.png").read_bytes() == b"older"
    assert (folder / READ_FOLDER / "receipt-2.png").exists()


def test_failed_read_moves_file_to_could_not_read_once(setup) -> None:
    database, folder, submitted, submit = setup
    folder.mkdir()
    photo = folder / "blurry.png"
    photo.write_bytes(receipt_png())
    make_old(photo)
    scan_case_files(database, folder, submit=submit)
    _set_job_stage(database, submitted[0], status="failed", stage="Could not read receipt", message="", error="boom")

    scan_case_files(database, folder, submit=submit)

    assert not (folder / READ_FOLDER / "blurry.png").exists()
    assert (folder / COULD_NOT_READ_FOLDER / "blurry.png").exists()
    assert get_receipt_job(database, submitted[0])["origin_path"] is None


def test_multi_page_pdf_is_read_as_one_receipt(setup) -> None:
    database, folder, submitted, submit = setup
    folder.mkdir()
    pages = [Image.open(BytesIO(receipt_png(f"PAGE {n}"))).convert("RGB") for n in (1, 2)]
    pdf = folder / "order.pdf"
    pages[0].save(pdf, format="PDF", save_all=True, append_images=pages[1:])
    make_old(pdf)

    result = scan_case_files(database, folder, submit=submit)

    assert result.queued == ["order.pdf"]
    assert get_receipt_job(database, submitted[0])["page_count"] == 2


def test_add_files_writes_complete_files_with_unique_names(tmp_path) -> None:
    folder = tmp_path / "Case Files"
    written = add_files_to_case_files(
        folder, [("IMG_1.HEIC", b"one"), ("IMG_1.HEIC", b"two")]
    )
    assert [path.name for path in written] == ["IMG_1.HEIC", "IMG_1-2.HEIC"]
    assert sorted(path.name for path in folder.iterdir()) == ["IMG_1-2.HEIC", "IMG_1.HEIC"]
    with pytest.raises(InvalidImageError):
        add_files_to_case_files(folder, [("notes.txt", b"x")])


def test_added_files_are_read_at_once(setup) -> None:
    database, folder, submitted, submit = setup
    written = add_files_to_case_files(folder, [("phone.png", receipt_png())])
    result = scan_case_files(
        database, folder, ready={str(path) for path in written}, submit=submit
    )
    assert result.queued == ["phone.png"]


def test_watcher_check_respects_the_on_off_setting(setup, monkeypatch) -> None:
    database, folder, _, _ = setup
    import receipt_reader.case_files as case_files

    monkeypatch.setattr(case_files, "submit_local_receipt_job", lambda *_: True)
    folder.mkdir()
    photo = folder / "r.png"
    photo.write_bytes(receipt_png())
    make_old(photo)
    watcher = CaseFilesWatcher(database)

    watcher.configure(folder=folder, enabled=False)
    assert watcher.check_now() is None
    assert photo.exists()

    watcher.configure(folder=folder, enabled=True)
    result = watcher.check_now()
    assert result is not None and result.queued == ["r.png"]
    assert watcher.status.last_check is not None


def test_older_job_table_gains_origin_columns(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            CREATE TABLE receipt_processing_jobs (
                id TEXT PRIMARY KEY, image_hash TEXT NOT NULL, status TEXT NOT NULL,
                stage TEXT NOT NULL, message TEXT NOT NULL, language TEXT NOT NULL,
                page_count INTEGER NOT NULL, result_json TEXT, error TEXT,
                saved_receipt_id INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "INSERT INTO receipt_processing_jobs VALUES "
            "('old', 'h', 'review', 'Waiting', '', 'en', 1, '{}', NULL, NULL, '2026-12-01T00:00:00+00:00', '2026-12-01T00:00:00+00:00')"
        )
    initialize_receipt_jobs(database)
    initialize_receipt_jobs(database)  # running twice is safe
    assert list_unfinished_receipt_jobs(database)[0]["origin"] == "upload"
