"""RL-122: a Local AI second opinion is kept with its open review."""

from decimal import Decimal
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from receipt_reader import jobs, local_llm
from receipt_reader.local_llm import (
    EvidenceItem,
    LocalLlmPreview,
    preview_from_dict,
    preview_to_dict,
)
from receipt_reader.models import ReceiptExtraction

CAMERA_OCR = "\n".join([
    "Item Qty Price Total", "Description",
    "601-10171 1 59.90 59.90", "SmallRig Sling Handle for DJI",
    "Subtotal 59.90", "Tax 4.94", "Total 64.84",
])
SUGGESTION = {
    "name_quote": "SmallRig Sling Handle for DJI", "name_lines": [4],
    "amount_text": "59.90", "amount_line": 3, "amount_occurrence": 2,
}


def sample_preview(sent_lines=(3, 4)) -> LocalLlmPreview:
    return LocalLlmPreview(
        model="qwen3.5:4b",
        model_digest="digest",
        elapsed_seconds=12.5,
        items=(
            EvidenceItem(
                name="SmallRig Sling Handle for DJI",
                line_total=Decimal("59.90"),
                name_lines=(4,),
                amount_line=3,
                amount_span=(20, 25),
                source_text="601-10171 1 59.90 59.90",
            ),
        ),
        rejected=("Row 2 was not printed.",),
        sent_lines=sent_lines,
    )


def test_preview_round_trips_through_json() -> None:
    for sent in ((3, 4), None):
        preview = sample_preview(sent)
        assert preview_from_dict(json.loads(json.dumps(preview_to_dict(preview)))) == preview


def review_job(database: Path) -> str:
    job_id, _ = jobs.create_local_receipt_job(
        database,
        image_hash="rl-122",
        prepared_pages=[b"page"],
        language="en",
        source_files=[],
    )
    receipt = ReceiptExtraction(
        store_name="Synthetic Camera Shop", transaction_date=None, currency="USD",
        items=[], subtotal=59.90, tax=4.94, total=64.84, confidence=0.8, notes=[],
    )
    jobs._set_job_stage(
        database, job_id, status="review", stage="Waiting for review",
        message="OCR finished.",
        result={
            "receipt": receipt.model_dump(mode="json"),
            "image_hash": "rl-122",
            "extraction_method": "local-paddleocr",
            "ocr_text": CAMERA_OCR,
            "line_decisions": [],
            "missing_item_candidates": [],
        },
    )
    return job_id


def test_opinion_is_stored_and_released_with_the_job(tmp_path: Path) -> None:
    database = tmp_path / "receipts.db"
    job_id = review_job(database)
    opinion = {"ocr_hash": "h", "model": "qwen3.5:4b", "preview": preview_to_dict(sample_preview())}
    assert jobs.save_job_ai_opinion(database, job_id, opinion)
    assert jobs.get_job_ai_opinion(database, job_id) == opinion
    # Running it again replaces the stored answer.
    opinion["model"] = "qwen3.5:2b"
    jobs.save_job_ai_opinion(database, job_id, opinion)
    assert jobs.get_job_ai_opinion(database, job_id)["model"] == "qwen3.5:2b"
    assert jobs.discard_receipt_job(database, job_id)
    assert jobs.get_job_ai_opinion(database, job_id) is None
    assert jobs.get_receipt_job(database, job_id)["ai_opinion_json"] is None
    # A closed review does not take a new one.
    assert not jobs.save_job_ai_opinion(database, job_id, opinion)


def test_saving_the_receipt_clears_the_opinion(tmp_path: Path) -> None:
    database = tmp_path / "receipts.db"
    job_id = review_job(database)
    jobs.save_job_ai_opinion(database, job_id, {"ocr_hash": "h"})
    jobs.finish_receipt_job(database, job_id, 1)
    assert jobs.get_receipt_job(database, job_id)["ai_opinion_json"] is None


def test_older_database_gains_the_column(tmp_path: Path) -> None:
    import sqlite3

    database = tmp_path / "receipts.db"
    jobs.initialize_receipt_jobs(database)
    with sqlite3.connect(database) as connection:
        connection.execute("ALTER TABLE receipt_processing_jobs DROP COLUMN ai_opinion_json")
    jobs.initialize_receipt_jobs(database)
    with sqlite3.connect(database) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(receipt_processing_jobs)")}
    assert "ai_opinion_json" in columns


def test_reload_shows_the_earlier_answer_without_asking_again(tmp_path, monkeypatch) -> None:
    requests: list[str] = []

    def request(path, payload, *, timeout, **_):
        requests.append(path)
        if path == "/api/tags":
            return {"models": [{"name": "qwen3.5:4b", "digest": "test-digest"}]}
        return {"done": True, "message": {"content": json.dumps({"items": [SUGGESTION]})}}

    monkeypatch.setattr(local_llm, "_request_json", request)
    monkeypatch.setenv("RECEIPT_DATA_DIR", str(tmp_path))
    job_id = review_job(tmp_path / "receipts.db")
    app_path = Path(__file__).parents[1] / "app.py"

    first = AppTest.from_file(app_path, default_timeout=30)
    first.query_params["job"] = job_id
    first.run()
    assert not first.exception
    next(b for b in first.button if b.label == "Get local AI second opinion").click().run()
    assert not first.exception
    assert requests == ["/api/tags", "/api/chat"]
    assert jobs.get_job_ai_opinion(tmp_path / "receipts.db", job_id) is not None

    # A reload (new browser session) on the same review.
    second = AppTest.from_file(app_path, default_timeout=30)
    second.query_params["job"] = job_id
    second.run()
    assert not second.exception
    assert requests == ["/api/tags", "/api/chat"]  # The model was not asked again.
    assert any("kept with this review" in info.value for info in second.info)
    assert any(
        b.label.startswith("Add to review table: SmallRig Sling Handle for DJI")
        for b in second.button
    )
    next(b for b in second.button if b.label.startswith("Add to review table")).click().run()
    assert not second.exception
    assert any("Added from Local AI" in s.value for s in second.success)

    # Discarding the review drops the stored answer.
    jobs.discard_receipt_job(tmp_path / "receipts.db", job_id)
    assert jobs.get_job_ai_opinion(tmp_path / "receipts.db", job_id) is None
