"""Reprocess a saved receipt from its archived original files (RL-129).

The saved record is never changed here. Reprocessing reads the archived
original(s) again with the current code into a normal review job; the user
then compares and chooses "Update saved receipt" to replace the saved fields.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .case_files import prepare_file_pages
from .database import get_receipt, list_receipt_sources, read_receipt_source
from .image_utils import InvalidImageError, prepared_pages_hash
from .jobs import ORIGIN_REPROCESS, create_local_receipt_job
from .models import ReceiptExtraction


class ReprocessError(ValueError):
    """The saved receipt cannot be read again (no usable original files)."""


def reprocess_unavailable_reason(sources: list[dict[str, Any]]) -> str | None:
    """Why the Reprocess button can't be used, or None when it can."""

    if not sources:
        return "No original photo was saved with this receipt, so there is nothing to read again."
    if any(not source.get("exists") for source in sources):
        return "An original file for this receipt is missing, so it can't be read again."
    if any(not source.get("checksum_ok") for source in sources):
        return "An original file for this receipt failed its integrity check, so it can't be read again."
    return None


def load_reprocess_pages(
    database_path: str | Path,
    receipt_id: int,
    *,
    source_archive_dir: str | Path | None = None,
) -> tuple[list[bytes], list[dict[str, object]]]:
    """Prepared pages and source files from a saved receipt's archived originals."""

    sources = list_receipt_sources(
        database_path, receipt_id, source_archive_dir=source_archive_dir
    )
    reason = reprocess_unavailable_reason(sources)
    if reason:
        raise ReprocessError(reason)
    pages: list[bytes] = []
    source_files: list[dict[str, object]] = []
    for source in sources:
        metadata, data = read_receipt_source(
            database_path, int(source["id"]), source_archive_dir=source_archive_dir
        )
        filename = str(metadata["original_filename"] or "receipt source")
        try:
            pages.extend(prepare_file_pages(Path(filename), data))
        except InvalidImageError as exc:
            raise ReprocessError(f"{filename}: {exc}") from exc
        source_files.append(
            {
                "filename": filename,
                "media_type": str(metadata["media_type"] or "application/octet-stream"),
                "data": data,
            }
        )
    return pages, source_files


def start_reprocess_job(
    database_path: str | Path,
    receipt_id: int,
    *,
    language: str,
    source_archive_dir: str | Path | None = None,
) -> tuple[str, bool]:
    """Queue a review job that reads a saved receipt's originals again.

    The job remembers the saved receipt id, so the review offers "Update
    saved receipt" for that record even if the prepared image hash changed.
    """

    if get_receipt(database_path, receipt_id) is None:
        raise ReprocessError("The selected receipt no longer exists.")
    pages, source_files = load_reprocess_pages(
        database_path, receipt_id, source_archive_dir=source_archive_dir
    )
    return create_local_receipt_job(
        database_path,
        image_hash=prepared_pages_hash(pages),
        prepared_pages=pages,
        language=language,
        source_files=source_files,
        origin=ORIGIN_REPROCESS,
        origin_path=str(int(receipt_id)),
    )


def reprocess_target_id(job: dict[str, Any] | None) -> int | None:
    """The saved receipt id a reprocess job belongs to, if any."""

    if not job or job.get("origin") != ORIGIN_REPROCESS:
        return None
    try:
        return int(str(job.get("origin_path") or ""))
    except ValueError:
        return None


def _money(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _money_text(value: float | None) -> str:
    return "—" if value is None else f"${value:,.2f}"


def _item_key(item: dict[str, Any]) -> tuple[str, float | None]:
    return (" ".join(str(item.get("name") or "").casefold().split()), _money(item.get("line_total")))


def compare_with_saved(
    saved: dict[str, Any], new: ReceiptExtraction | dict[str, Any]
) -> list[dict[str, str]]:
    """List what differs between the saved record and the new reading.

    Returns rows with "What", "Saved" and "New reading". Items are matched by
    name and line price, so a renamed or repriced row shows as one removed and
    one added row. An empty list means the new reading matches the saved one.
    """

    new_data = new.model_dump() if isinstance(new, ReceiptExtraction) else dict(new)
    changes: list[dict[str, str]] = []

    for label, field in (("Store", "store_name"), ("Date", "transaction_date")):
        old_value = str(saved.get(field) or "").strip()
        new_value = str(new_data.get(field) or "").strip()
        if old_value != new_value:
            changes.append({"What": label, "Saved": old_value or "—", "New reading": new_value or "—"})

    for label, field in (("Subtotal", "subtotal"), ("Tax", "tax"), ("Total", "total")):
        old_amount, new_amount = _money(saved.get(field)), _money(new_data.get(field))
        if old_amount != new_amount:
            changes.append(
                {"What": label, "Saved": _money_text(old_amount), "New reading": _money_text(new_amount)}
            )

    saved_items = list(saved.get("items") or [])
    new_items = list(new_data.get("items") or [])
    if len(saved_items) != len(new_items):
        changes.append(
            {"What": "Item rows", "Saved": str(len(saved_items)), "New reading": str(len(new_items))}
        )

    remaining = [_item_key(item) for item in new_items]
    removed: list[dict[str, Any]] = []
    for item in saved_items:
        key = _item_key(item)
        if key in remaining:
            remaining.remove(key)
        else:
            removed.append(item)
    saved_keys = [_item_key(item) for item in saved_items]
    added: list[dict[str, Any]] = []
    for item in new_items:
        key = _item_key(item)
        if key in saved_keys:
            saved_keys.remove(key)
        else:
            added.append(item)

    for item in removed:
        changes.append(
            {
                "What": "Item only in saved",
                "Saved": f"{item.get('name') or '—'} {_money_text(_money(item.get('line_total')))}",
                "New reading": "—",
            }
        )
    for item in added:
        changes.append(
            {
                "What": "Item only in new reading",
                "Saved": "—",
                "New reading": f"{item.get('name') or '—'} {_money_text(_money(item.get('line_total')))}",
            }
        )
    return changes
