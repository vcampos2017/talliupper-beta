"""Persistent, reload-safe local receipt processing jobs."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import local_pipeline
from .database import apply_remembered_categories
from .pdf_utils import pdf_page_count
from .walmart_invoice import parse_walmart_invoice_pdf
from .ocr_diagnostic import DiagnosticPipelineError, OcrDiagnosticTrace, build_ocr_diagnostic


ACTIVE_JOB_STATUSES = {"queued", "processing"}
JOB_SCHEMA = """
CREATE TABLE IF NOT EXISTS receipt_processing_jobs (
    id TEXT PRIMARY KEY,
    image_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    stage TEXT NOT NULL,
    message TEXT NOT NULL,
    language TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    result_json TEXT,
    error TEXT,
    saved_receipt_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_receipt_processing_jobs_hash_status
ON receipt_processing_jobs(image_hash, status);

CREATE TABLE IF NOT EXISTS receipt_processing_pages (
    job_id TEXT NOT NULL REFERENCES receipt_processing_jobs(id) ON DELETE CASCADE,
    page_order INTEGER NOT NULL,
    image_bytes BLOB NOT NULL,
    PRIMARY KEY (job_id, page_order)
);

CREATE TABLE IF NOT EXISTS receipt_processing_sources (
    job_id TEXT NOT NULL REFERENCES receipt_processing_jobs(id) ON DELETE CASCADE,
    source_order INTEGER NOT NULL,
    filename TEXT NOT NULL,
    media_type TEXT NOT NULL,
    source_bytes BLOB NOT NULL,
    PRIMARY KEY (job_id, source_order)
);
"""

_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="talliupper-ocr")
_IN_FLIGHT: set[str] = set()
_IN_FLIGHT_LOCK = threading.Lock()
_DIAGNOSTICS: OrderedDict[str, tuple[float, OcrDiagnosticTrace, Any | None, object | None]] = OrderedDict()
_DIAGNOSTIC_TTL_SECONDS = 30 * 60
_DIAGNOSTIC_MAX_ENTRIES = 16


def _remember_diagnostic(job_id: str, trace: OcrDiagnosticTrace, parsed: Any = None, error: object = None) -> None:
    """Keep diagnostics briefly in process memory; never write them to SQLite."""
    with _IN_FLIGHT_LOCK:
        now = time.monotonic()
        for key, (created, *_rest) in list(_DIAGNOSTICS.items()):
            if now - created > _DIAGNOSTIC_TTL_SECONDS:
                del _DIAGNOSTICS[key]
        _DIAGNOSTICS[job_id] = (now, trace, parsed, error)
        _DIAGNOSTICS.move_to_end(job_id)
        while len(_DIAGNOSTICS) > _DIAGNOSTIC_MAX_ENTRIES:
            _DIAGNOSTICS.popitem(last=False)


def get_receipt_job_diagnostic(
    database_path: str | Path, job_id: str
) -> dict[str, Any] | None:
    """Return an ephemeral diagnostic for a completed or failed local OCR job."""
    job = get_receipt_job(database_path, job_id)
    if job is None or str(job["status"]) not in {"review", "failed"}:
        return None
    with _IN_FLIGHT_LOCK:
        entry = _DIAGNOSTICS.get(job_id)
        if entry is None or time.monotonic() - entry[0] > _DIAGNOSTIC_TTL_SECONDS:
            _DIAGNOSTICS.pop(job_id, None)
            return None
    _created, trace, parsed, error = entry
    return build_ocr_diagnostic(trace, parsed=parsed, error=error)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _connect(database_path: str | Path) -> sqlite3.Connection:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def _terminal(job_id: str, stage: str, message: str) -> None:
    timestamp = time.strftime("%H:%M:%S")
    print(
        f"[TalliUpper {timestamp}] JOB {job_id[:8]} | {stage:<9} {message}",
        flush=True,
    )


CLOSED_JOB_STATUSES = ("finished", "discarded")


# RL-114: where a job came from. "upload" is the Read receipt page;
# "case_files" is a file picked up from Talli's Case Files folder.
ORIGIN_UPLOAD = "upload"
ORIGIN_CASE_FILES = "case_files"
# RL-129: a saved receipt read again from its archived originals; origin_path
# holds the saved receipt id.
ORIGIN_REPROCESS = "reprocess"


def _add_missing_job_columns(connection: sqlite3.Connection) -> None:
    """Additive migration: older databases gain the RL-114 origin columns
    and the RL-122 AI second opinion column."""

    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(receipt_processing_jobs)")
    }
    if "origin" not in columns:
        connection.execute(
            "ALTER TABLE receipt_processing_jobs "
            f"ADD COLUMN origin TEXT NOT NULL DEFAULT '{ORIGIN_UPLOAD}'"
        )
    if "origin_path" not in columns:
        connection.execute(
            "ALTER TABLE receipt_processing_jobs ADD COLUMN origin_path TEXT"
        )
    if "ai_opinion_json" not in columns:
        # RL-122: the Local AI second opinion for an open review.
        connection.execute(
            "ALTER TABLE receipt_processing_jobs ADD COLUMN ai_opinion_json TEXT"
        )


def initialize_receipt_jobs(database_path: str | Path) -> None:
    with _connect(database_path) as connection:
        connection.executescript(JOB_SCHEMA)
        _add_missing_job_columns(connection)
        # RL-107: a job's stored upload is only needed while its review is
        # open. Release copies left behind by reviews that were already saved
        # or discarded (including ones from before this cleanup existed).
        for table in ("receipt_processing_pages", "receipt_processing_sources"):
            connection.execute(
                f"""
                DELETE FROM {table}
                WHERE job_id IN (
                    SELECT id FROM receipt_processing_jobs
                    WHERE status IN (?, ?)
                )
                """,
                CLOSED_JOB_STATUSES,
            )
        connection.execute(
            """
            UPDATE receipt_processing_jobs SET ai_opinion_json = NULL
            WHERE status IN (?, ?) AND ai_opinion_json IS NOT NULL
            """,
            CLOSED_JOB_STATUSES,
        )


def create_local_receipt_job(
    database_path: str | Path,
    *,
    image_hash: str,
    prepared_pages: list[bytes],
    language: str,
    source_files: list[dict[str, object]],
    origin: str = ORIGIN_UPLOAD,
    origin_path: str | None = None,
) -> tuple[str, bool]:
    """Create one durable job, or reconnect to the active job for this image.

    ``origin`` and ``origin_path`` record where the receipt came from, e.g. a
    file in Talli's Case Files folder (RL-114).
    """

    if not prepared_pages:
        raise ValueError("Select at least one prepared receipt image.")
    initialize_receipt_jobs(database_path)
    with _connect(database_path) as connection:
        existing = connection.execute(
            """
            SELECT id
            FROM receipt_processing_jobs
            WHERE image_hash = ? AND status IN ('queued', 'processing')
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (image_hash,),
        ).fetchone()
        if existing is not None:
            return str(existing["id"]), False

        job_id = uuid.uuid4().hex
        timestamp = _now()
        connection.execute(
            """
            INSERT INTO receipt_processing_jobs (
                id, image_hash, status, stage, message, language, page_count,
                created_at, updated_at, origin, origin_path
            ) VALUES (?, ?, 'queued', 'Queued', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                image_hash,
                "Receipt submitted once and waiting for the local OCR worker.",
                language,
                len(prepared_pages),
                timestamp,
                timestamp,
                origin,
                origin_path,
            ),
        )
        connection.executemany(
            """
            INSERT INTO receipt_processing_pages (job_id, page_order, image_bytes)
            VALUES (?, ?, ?)
            """,
            [
                (job_id, page_order, sqlite3.Binary(page))
                for page_order, page in enumerate(prepared_pages, start=1)
            ],
        )
        connection.executemany(
            """
            INSERT INTO receipt_processing_sources (
                job_id, source_order, filename, media_type, source_bytes
            ) VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    job_id,
                    source_order,
                    str(source.get("filename") or "receipt source"),
                    str(source.get("media_type") or "application/octet-stream"),
                    sqlite3.Binary(bytes(source.get("data") or b"")),
                )
                for source_order, source in enumerate(source_files, start=1)
            ],
        )
    _terminal(job_id, "QUEUED", f"{len(prepared_pages)} image(s) stored on the server.")
    return job_id, True


def get_receipt_job(
    database_path: str | Path, job_id: str
) -> dict[str, Any] | None:
    if not job_id:
        return None
    initialize_receipt_jobs(database_path)
    with _connect(database_path) as connection:
        row = connection.execute(
            "SELECT * FROM receipt_processing_jobs WHERE id = ?", (job_id,)
        ).fetchone()
    return dict(row) if row is not None else None


def list_unfinished_receipt_jobs(
    database_path: str | Path, *, limit: int = 10
) -> list[dict[str, Any]]:
    """Return reviews that were read but never saved or discarded (RL-107).

    Each entry has the job id, when it was started (UTC ISO text), how many
    images it holds, and the store, date and total that OCR read, so the user
    can recognize the receipt and resume it from any device.
    """

    initialize_receipt_jobs(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, created_at, page_count, result_json, origin
            FROM receipt_processing_jobs
            WHERE status = 'review'
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    unfinished: list[dict[str, Any]] = []
    for row in rows:
        receipt: dict[str, Any] = {}
        try:
            receipt = dict(json.loads(str(row["result_json"] or "{}")).get("receipt") or {})
        except (TypeError, ValueError, AttributeError):
            receipt = {}
        unfinished.append(
            {
                "id": str(row["id"]),
                "created_at": str(row["created_at"]),
                "page_count": int(row["page_count"] or 0),
                "store_name": str(receipt.get("store_name") or "").strip(),
                "transaction_date": str(receipt.get("transaction_date") or "").strip(),
                "total": receipt.get("total"),
                "origin": str(row["origin"] or ORIGIN_UPLOAD),
            }
        )
    return unfinished


def find_open_job_for_image(
    database_path: str | Path, image_hash: str
) -> dict[str, Any] | None:
    """Return a queued, processing or unsaved-review job for this image."""

    initialize_receipt_jobs(database_path)
    with _connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT id, status, origin FROM receipt_processing_jobs
            WHERE image_hash = ? AND status IN ('queued', 'processing', 'review')
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (image_hash,),
        ).fetchone()
    return dict(row) if row is not None else None


def count_jobs_by_origin(database_path: str | Path, origin: str) -> dict[str, int]:
    """Count open jobs from one origin: being read and waiting for review."""

    initialize_receipt_jobs(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT status, COUNT(*) AS n FROM receipt_processing_jobs
            WHERE origin = ? AND status IN ('queued', 'processing', 'review')
            GROUP BY status
            """,
            (origin,),
        ).fetchall()
    counts = {str(row["status"]): int(row["n"]) for row in rows}
    return {
        "reading": counts.get("queued", 0) + counts.get("processing", 0),
        "review": counts.get("review", 0),
    }


def list_failed_jobs_with_files(
    database_path: str | Path, origin: str
) -> list[dict[str, Any]]:
    """Failed jobs from one origin whose source file has not been moved yet."""

    initialize_receipt_jobs(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, origin_path, error FROM receipt_processing_jobs
            WHERE origin = ? AND status = 'failed' AND origin_path IS NOT NULL
            """,
            (origin,),
        ).fetchall()
    return [dict(row) for row in rows]


def set_job_origin_path(
    database_path: str | Path, job_id: str, origin_path: str | None
) -> None:
    with _connect(database_path) as connection:
        connection.execute(
            "UPDATE receipt_processing_jobs SET origin_path = ? WHERE id = ?",
            (origin_path, job_id),
        )


def count_unfinished_receipt_jobs(
    database_path: str | Path, *, started_before: str | None = None
) -> int:
    """Count reviews read but never saved or discarded (optionally older ones)."""

    initialize_receipt_jobs(database_path)
    query = "SELECT COUNT(*) FROM receipt_processing_jobs WHERE status = 'review'"
    params: tuple[str, ...] = ()
    if started_before:
        query += " AND created_at < ?"
        params = (started_before,)
    with _connect(database_path) as connection:
        return int(connection.execute(query, params).fetchone()[0])


def discard_unfinished_receipt_jobs(
    database_path: str | Path, *, started_before: str
) -> int:
    """Discard every unsaved review started before a UTC ISO time.

    Jobs still being read are never touched. Saved receipts are separate
    and are not affected. Returns how many reviews were discarded.
    """

    initialize_receipt_jobs(database_path)
    with _connect(database_path) as connection:
        ids = [
            str(row["id"])
            for row in connection.execute(
                """
                SELECT id FROM receipt_processing_jobs
                WHERE status = 'review' AND created_at < ?
                """,
                (started_before,),
            ).fetchall()
        ]
        timestamp = _now()
        for job_id in ids:
            connection.execute(
                """
                UPDATE receipt_processing_jobs
                SET status = 'discarded', stage = 'Discarded',
                    message = 'Old unsaved review discarded.', updated_at = ?
                WHERE id = ?
                """,
                (timestamp, job_id),
            )
            _release_job_files(connection, job_id)
    with _IN_FLIGHT_LOCK:
        for job_id in ids:
            _DIAGNOSTICS.pop(job_id, None)
    if ids:
        _terminal("bulk", "DISCARDED", f"{len(ids)} old unsaved review(s) discarded.")
    return len(ids)


def get_receipt_job_result(
    database_path: str | Path, job_id: str
) -> dict[str, Any] | None:
    job = get_receipt_job(database_path, job_id)
    if not job or not job.get("result_json"):
        return None
    return json.loads(str(job["result_json"]))


def save_job_ai_opinion(
    database_path: str | Path, job_id: str, opinion: dict[str, Any]
) -> bool:
    """Keep a review's Local AI second opinion with its job (RL-122).

    Only open reviews keep one; a saved or discarded job is left alone.
    Running the second opinion again replaces the stored one.
    """

    if not job_id:
        return False
    initialize_receipt_jobs(database_path)
    with _connect(database_path) as connection:
        cursor = connection.execute(
            f"""
            UPDATE receipt_processing_jobs
            SET ai_opinion_json = ?
            WHERE id = ? AND status NOT IN ({", ".join("?" for _ in CLOSED_JOB_STATUSES)})
            """,
            (json.dumps(opinion), job_id, *CLOSED_JOB_STATUSES),
        )
    return cursor.rowcount > 0


def get_job_ai_opinion(
    database_path: str | Path, job_id: str
) -> dict[str, Any] | None:
    """The stored Local AI second opinion for an open review, if any (RL-122)."""

    job = get_receipt_job(database_path, job_id)
    if not job or job.get("status") in CLOSED_JOB_STATUSES or not job.get("ai_opinion_json"):
        return None
    try:
        opinion = json.loads(str(job["ai_opinion_json"]))
    except ValueError:
        return None
    return opinion if isinstance(opinion, dict) else None


def get_receipt_job_sources(
    database_path: str | Path, job_id: str
) -> list[dict[str, object]]:
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT filename, media_type, source_bytes
            FROM receipt_processing_sources
            WHERE job_id = ?
            ORDER BY source_order
            """,
            (job_id,),
        ).fetchall()
    return [
        {
            "filename": str(row["filename"]),
            "media_type": str(row["media_type"]),
            "data": bytes(row["source_bytes"]),
        }
        for row in rows
    ]


def _load_pages(database_path: str | Path, job_id: str) -> list[bytes]:
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT image_bytes
            FROM receipt_processing_pages
            WHERE job_id = ?
            ORDER BY page_order
            """,
            (job_id,),
        ).fetchall()
    return [bytes(row["image_bytes"]) for row in rows]


def _set_job_stage(
    database_path: str | Path,
    job_id: str,
    *,
    status: str,
    stage: str,
    message: str,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    with _connect(database_path) as connection:
        connection.execute(
            """
            UPDATE receipt_processing_jobs
            SET status = ?, stage = ?, message = ?, result_json = COALESCE(?, result_json),
                error = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                status,
                stage,
                message,
                json.dumps(result) if result is not None else None,
                error,
                _now(),
                job_id,
            ),
        )


def finish_receipt_job(
    database_path: str | Path, job_id: str, saved_receipt_id: int
) -> None:
    with _connect(database_path) as connection:
        connection.execute(
            """
            UPDATE receipt_processing_jobs
            SET status = 'finished', stage = 'Finished',
                message = 'Receipt verified and saved.',
                saved_receipt_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (saved_receipt_id, _now(), job_id),
        )
        _release_job_files(connection, job_id)
    with _IN_FLIGHT_LOCK:
        _DIAGNOSTICS.pop(job_id, None)
    _terminal(job_id, "FINISHED", f"Saved as receipt {saved_receipt_id}.")


def _release_job_files(connection: sqlite3.Connection, job_id: str) -> None:
    """Delete the stored upload and prepared pages once a review is closed."""

    connection.execute(
        "DELETE FROM receipt_processing_pages WHERE job_id = ?", (job_id,)
    )
    connection.execute(
        "DELETE FROM receipt_processing_sources WHERE job_id = ?", (job_id,)
    )
    connection.execute(
        "UPDATE receipt_processing_jobs SET ai_opinion_json = NULL WHERE id = ?",
        (job_id,),
    )


def discard_receipt_job(database_path: str | Path, job_id: str) -> bool:
    """Close an unsaved review and delete its stored upload (RL-107).

    A job that is still queued or being read is left alone, so the OCR worker
    never loses its pages mid-run. Returns True when the job was discarded.
    """

    initialize_receipt_jobs(database_path)
    with _connect(database_path) as connection:
        row = connection.execute(
            "SELECT status FROM receipt_processing_jobs WHERE id = ?", (job_id,)
        ).fetchone()
        if row is None:
            return False
        status = str(row["status"])
        if status in ACTIVE_JOB_STATUSES or status in CLOSED_JOB_STATUSES:
            return False
        connection.execute(
            """
            UPDATE receipt_processing_jobs
            SET status = 'discarded', stage = 'Discarded',
                message = 'Review discarded before saving.', updated_at = ?
            WHERE id = ?
            """,
            (_now(), job_id),
        )
        _release_job_files(connection, job_id)
    with _IN_FLIGHT_LOCK:
        _DIAGNOSTICS.pop(job_id, None)
    _terminal(job_id, "DISCARDED", "Review discarded; stored upload deleted.")
    return True


def _run_local_receipt_job(database_path: str | Path, job_id: str) -> None:
    started = time.perf_counter()
    try:
        job = get_receipt_job(database_path, job_id)
        if job is None or str(job["status"]) not in ACTIVE_JOB_STATUSES:
            return
        pages = _load_pages(database_path, job_id)
        if not pages:
            raise RuntimeError("The receipt job has no prepared image pages.")
        _set_job_stage(
            database_path,
            job_id,
            status="processing",
            stage="Reading receipt",
            message=(
                "Local OCR is loading models and reading receipt lines. "
                "It is safe to refresh Safari."
            ),
        )
        _terminal(job_id, "START", f"Reading {len(pages)} stored image(s).")
        sources = get_receipt_job_sources(database_path, job_id)
        result = None
        if len(sources) == 1 and str(sources[0]["filename"]).lower().endswith(".pdf"):
            pdf_bytes = bytes(sources[0]["data"])
            if pdf_page_count(pdf_bytes) == len(pages):
                result = parse_walmart_invoice_pdf(pdf_bytes)
        if result is None:
            result = (
                local_pipeline.process_receipt_locally(
                    pages[0], language=str(job["language"])
                )
                if len(pages) == 1
                else local_pipeline.process_receipt_pages_locally(
                    pages, language=str(job["language"])
                )
            )
        receipt = apply_remembered_categories(
            database_path, result.parsed.receipt
        )
        diagnostic_trace = getattr(result, "diagnostic", None)
        if diagnostic_trace is not None:
            _remember_diagnostic(job_id, diagnostic_trace, result.parsed)
        payload = {
            "receipt": receipt.model_dump(mode="json"),
            "image_hash": str(job["image_hash"]),
            "extraction_method": result.ocr.engine,
            "ocr_text": result.ocr.text,
            "line_decisions": [
                asdict(decision) for decision in result.parsed.decisions
            ],
            "missing_item_candidates": [
                asdict(candidate)
                for candidate in result.parsed.missing_item_candidates
            ],
        }
        _set_job_stage(
            database_path,
            job_id,
            status="review",
            stage="Waiting for review",
            message="OCR finished. Reconnecting Safari to the review screen.",
            result=payload,
        )
        _terminal(
            job_id,
            "REVIEW",
            f"{len(result.ocr.lines)} OCR lines and "
            f"{len(receipt.items)} item rows ready in "
            f"{time.perf_counter() - started:.1f}s.",
        )
    except Exception as exc:
        trace = exc.trace if isinstance(exc, DiagnosticPipelineError) else OcrDiagnosticTrace(stage="failed_before_ocr")
        original_error = exc.original_error if isinstance(exc, DiagnosticPipelineError) else exc
        _remember_diagnostic(job_id, trace, error=original_error)
        _set_job_stage(
            database_path,
            job_id,
            status="failed",
            stage="Could not read receipt",
            message="The receipt job stopped. Review the terminal error and try again.",
            error=f"{type(original_error).__name__}: {original_error}",
        )
        _terminal(job_id, "ERROR", f"{type(exc).__name__}: {exc}")
    finally:
        with _IN_FLIGHT_LOCK:
            _IN_FLIGHT.discard(job_id)


def submit_local_receipt_job(database_path: str | Path, job_id: str) -> bool:
    """Submit at most one worker future for a durable receipt job."""

    job = get_receipt_job(database_path, job_id)
    if job is None or str(job["status"]) not in ACTIVE_JOB_STATUSES:
        return False
    with _IN_FLIGHT_LOCK:
        if job_id in _IN_FLIGHT:
            return False
        _IN_FLIGHT.add(job_id)
    _EXECUTOR.submit(_run_local_receipt_job, database_path, job_id)
    return True
