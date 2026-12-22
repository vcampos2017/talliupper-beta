from receipt_reader.jobs import (
    _remember_diagnostic,
    _set_job_stage,
    create_local_receipt_job,
    discard_receipt_job,
    finish_receipt_job,
    get_receipt_job,
    get_receipt_job_diagnostic,
    get_receipt_job_sources,
    initialize_receipt_jobs,
    list_unfinished_receipt_jobs,
    count_unfinished_receipt_jobs,
    discard_unfinished_receipt_jobs,
)
from receipt_reader.local_ocr import OcrLine, OcrResult
from receipt_reader.ocr_diagnostic import OcrDiagnosticTrace


def test_receipt_job_survives_new_database_connections(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    initialize_receipt_jobs(database)

    job_id, created = create_local_receipt_job(
        database,
        image_hash="abc123",
        prepared_pages=[b"prepared-image"],
        language="en",
        source_files=[
            {
                "filename": "receipt.png",
                "media_type": "image/png",
                "data": b"original-image",
            }
        ],
    )

    assert created is True
    job = get_receipt_job(database, job_id)
    assert job is not None
    assert job["status"] == "queued"
    assert job["page_count"] == 1
    assert get_receipt_job_sources(database, job_id) == [
        {
            "filename": "receipt.png",
            "media_type": "image/png",
            "data": b"original-image",
        }
    ]


def test_active_receipt_image_reconnects_instead_of_resubmitting(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    first_id, first_created = create_local_receipt_job(
        database,
        image_hash="same-image",
        prepared_pages=[b"first"],
        language="en",
        source_files=[],
    )
    second_id, second_created = create_local_receipt_job(
        database,
        image_hash="same-image",
        prepared_pages=[b"second"],
        language="en",
        source_files=[],
    )

    assert first_created is True
    assert second_created is False
    assert second_id == first_id


def test_finished_job_records_saved_receipt_and_releases_page_bytes(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    job_id, _ = create_local_receipt_job(
        database,
        image_hash="finish-me",
        prepared_pages=[b"prepared"],
        language="en",
        source_files=[],
    )

    finish_receipt_job(database, job_id, 42)

    job = get_receipt_job(database, job_id)
    assert job is not None
    assert job["status"] == "finished"
    assert job["saved_receipt_id"] == 42


def test_diagnostic_is_available_only_after_local_ocr_and_removed_when_saved(
    tmp_path,
) -> None:
    database = tmp_path / "receipts.db"
    job_id, _ = create_local_receipt_job(
        database,
        image_hash="diagnostic",
        prepared_pages=[b"receipt-image-bytes"],
        language="en",
        source_files=[],
    )
    trace = OcrDiagnosticTrace(
        standard=OcrResult(
            (
                OcrLine(
                    "Call 555-222-1234 or email person@example.com card 4111 1111 1111 1111",
                    0.9,
                    (1, 2, 3, 4),
                ),
            ),
            "test",
        ),
        stage="complete",
    )
    _remember_diagnostic(job_id, trace)

    # Queued work cannot expose diagnostics, even if a trace was retained.
    assert get_receipt_job_diagnostic(database, job_id) is None

    _set_job_stage(
        database,
        job_id,
        status="review",
        stage="Waiting for review",
        message="OCR finished.",
    )
    diagnostic = get_receipt_job_diagnostic(database, job_id)
    assert diagnostic is not None
    exported = str(diagnostic)
    persisted_job = str(get_receipt_job(database, job_id))
    assert "receipt-image-bytes" not in exported
    assert "555-222-1234" not in persisted_job
    assert "555-222-1234" not in exported
    assert "person@example.com" not in exported
    assert "4111 1111 1111 1111" not in exported

    finish_receipt_job(database, job_id, 42)
    assert get_receipt_job_diagnostic(database, job_id) is None


def test_failed_local_ocr_job_can_offer_its_in_memory_diagnostic(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    job_id, _ = create_local_receipt_job(
        database,
        image_hash="failed-diagnostic",
        prepared_pages=[b"prepared"],
        language="en",
        source_files=[],
    )
    _remember_diagnostic(job_id, OcrDiagnosticTrace(stage="failed:standard_ocr"))
    _set_job_stage(
        database,
        job_id,
        status="failed",
        stage="Could not read receipt",
        message="OCR stopped.",
        error="LocalOcrError: test failure",
    )

    diagnostic = get_receipt_job_diagnostic(database, job_id)
    assert diagnostic is not None
    assert diagnostic["metadata"]["processing_stage"] == "failed:standard_ocr"


def _job_with_source(database, image_hash: str) -> str:
    job_id, _ = create_local_receipt_job(
        database,
        image_hash=image_hash,
        prepared_pages=[b"prepared"],
        language="en",
        source_files=[
            {"filename": "receipt.jpg", "media_type": "image/jpeg", "data": b"photo"}
        ],
    )
    return job_id


def _stored_file_rows(database, job_id: str) -> int:
    import sqlite3

    with sqlite3.connect(database) as connection:
        return sum(
            connection.execute(
                f"SELECT COUNT(*) FROM {table} WHERE job_id = ?", (job_id,)
            ).fetchone()[0]
            for table in ("receipt_processing_pages", "receipt_processing_sources")
        )


def test_finished_job_releases_its_stored_upload(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    job_id = _job_with_source(database, "save-me")

    finish_receipt_job(database, job_id, 7)

    assert get_receipt_job_sources(database, job_id) == []
    assert _stored_file_rows(database, job_id) == 0


def test_discarded_review_deletes_its_stored_upload(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    job_id = _job_with_source(database, "discard-me")
    _set_job_stage(database, job_id, status="review", stage="Review", message="ready")

    assert discard_receipt_job(database, job_id) is True

    job = get_receipt_job(database, job_id)
    assert job is not None
    assert job["status"] == "discarded"
    assert _stored_file_rows(database, job_id) == 0
    # Discarding twice, or an unknown job, is harmless.
    assert discard_receipt_job(database, job_id) is False
    assert discard_receipt_job(database, "missing-job") is False


def test_discard_leaves_a_job_that_is_still_being_read(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    job_id = _job_with_source(database, "still-reading")

    assert discard_receipt_job(database, job_id) is False

    job = get_receipt_job(database, job_id)
    assert job is not None
    assert job["status"] == "queued"
    assert _stored_file_rows(database, job_id) == 2


def test_startup_releases_uploads_left_by_closed_jobs(tmp_path) -> None:
    import sqlite3

    database = tmp_path / "receipts.db"
    closed_id = _job_with_source(database, "closed-earlier")
    open_id = _job_with_source(database, "still-in-review")
    _set_job_stage(database, open_id, status="review", stage="Review", message="ready")
    # Simulate a job finished by an older version that kept its upload.
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE receipt_processing_jobs SET status = 'finished' WHERE id = ?",
            (closed_id,),
        )

    initialize_receipt_jobs(database)

    assert _stored_file_rows(database, closed_id) == 0
    assert _stored_file_rows(database, open_id) == 2
    assert get_receipt_job_sources(database, open_id)[0]["data"] == b"photo"


def test_unfinished_list_shows_only_open_reviews_with_receipt_details(tmp_path) -> None:
    database = tmp_path / "receipts.db"
    open_id = _job_with_source(database, "open-review")
    _set_job_stage(
        database, open_id, status="review", stage="Review", message="ready",
        result={"receipt": {"store_name": "QuikTrip", "transaction_date": "2026-12-08", "total": 30.5}},
    )
    saved_id = _job_with_source(database, "saved-review")
    _set_job_stage(database, saved_id, status="review", stage="Review", message="ready")
    finish_receipt_job(database, saved_id, 9)
    discarded_id = _job_with_source(database, "discarded-review")
    _set_job_stage(database, discarded_id, status="review", stage="Review", message="ready")
    discard_receipt_job(database, discarded_id)
    _job_with_source(database, "still-reading")

    unfinished = list_unfinished_receipt_jobs(database)

    assert [job["id"] for job in unfinished] == [open_id]
    assert unfinished[0]["store_name"] == "QuikTrip"
    assert unfinished[0]["transaction_date"] == "2026-12-08"
    assert unfinished[0]["total"] == 30.5


def test_bulk_discard_only_removes_older_unsaved_reviews(tmp_path) -> None:
    import sqlite3

    database = tmp_path / "receipts.db"
    old_ids = []
    for number in range(12):
        job_id = _job_with_source(database, f"old-{number}")
        _set_job_stage(database, job_id, status="review", stage="Review", message="ready")
        old_ids.append(job_id)
    new_id = _job_with_source(database, "today")
    _set_job_stage(database, new_id, status="review", stage="Review", message="ready")
    reading_id = _job_with_source(database, "still-reading")
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "UPDATE receipt_processing_jobs SET created_at = ? WHERE id = ?",
            [("2026-12-01T22:00:00+00:00", job_id) for job_id in old_ids + [reading_id]],
        )
    cutoff = "2026-12-08T06:00:00+00:00"

    assert count_unfinished_receipt_jobs(database) == 13
    assert count_unfinished_receipt_jobs(database, started_before=cutoff) == 12
    assert len(list_unfinished_receipt_jobs(database)) == 10

    assert discard_unfinished_receipt_jobs(database, started_before=cutoff) == 12

    assert [job["id"] for job in list_unfinished_receipt_jobs(database)] == [new_id]
    assert all(_stored_file_rows(database, job_id) == 0 for job_id in old_ids)
    assert get_receipt_job(database, reading_id)["status"] == "queued"
    assert _stored_file_rows(database, reading_id) == 2
