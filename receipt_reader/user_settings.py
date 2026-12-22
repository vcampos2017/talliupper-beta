"""Small per-computer settings that should survive an app restart (RL-90).

The settings live in ``settings.json`` beside the local database. They only
remember convenience choices; nothing here changes how a receipt is read.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

SETTINGS_FILENAME = "settings.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    # Ticks "Save a local copy of the original receipt files" on each receipt.
    "save_original_files": False,
    # Starts the local AI second opinion by itself on low-confidence receipts.
    "local_llm_auto_run": False,
    # Folder for the Store-Date-Time named copies. Empty means the default.
    "named_copy_folder": "",
    # RL-114: read receipts dropped into Talli's Case Files folder by itself.
    "case_files_enabled": True,
    # Folder TalliUpper watches for new receipts. Empty means the default.
    "case_files_folder": "",
    # RL-130: folder for standardized test reports. Empty means the default.
    "test_report_folder": "",
}


def default_named_copy_folder() -> Path:
    """Documents\\TalliUpper Receipts in the user's home folder."""

    return Path.home() / "Documents" / "TalliUpper Receipts"


def default_case_files_folder() -> Path:
    """Documents\\TalliUpper Case Files in the user's home folder (RL-114)."""

    return Path.home() / "Documents" / "TalliUpper Case Files"


def load_settings(data_dir: str | Path) -> dict[str, Any]:
    """Return saved settings merged over the defaults.

    A missing, unreadable or hand-damaged file falls back to the defaults
    instead of stopping the app.
    """

    settings = dict(DEFAULT_SETTINGS)
    path = Path(data_dir) / SETTINGS_FILENAME
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return settings
    if not isinstance(stored, dict):
        return settings
    for key, default in DEFAULT_SETTINGS.items():
        value = stored.get(key)
        if isinstance(value, type(default)):
            settings[key] = value
    return settings


def save_setting(data_dir: str | Path, key: str, value: Any) -> None:
    """Store one setting, keeping the others as they are."""

    if key not in DEFAULT_SETTINGS:
        raise KeyError(f"Unknown setting: {key}")
    settings = load_settings(data_dir)
    settings[key] = value
    directory = Path(data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / SETTINGS_FILENAME
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    temporary.replace(path)


# Printed times such as "12:17", "12:17:57 PM", "7:05pm". Hours and minutes
# must be valid, so prices like "12.17" and item codes are not mistaken for
# a time.
_TIME_PATTERN = re.compile(
    r"(?<![\d:.])(?P<hour>\d{1,2}):(?P<minute>\d{2})(?::\d{2})?"
    r"(?:\s*(?P<ampm>[AaPp])\.?\s*[Mm]\.?)?(?![\d:])"
)


def printed_receipt_time(ocr_text: str | None) -> str | None:
    """Return the first valid printed time on the receipt as 24-hour HHMM."""

    for match in _TIME_PATTERN.finditer(ocr_text or ""):
        hour = int(match.group("hour"))
        minute = int(match.group("minute"))
        ampm = (match.group("ampm") or "").casefold()
        if minute > 59:
            continue
        if ampm:
            if not 1 <= hour <= 12:
                continue
            hour = hour % 12 + (12 if ampm == "p" else 0)
        elif hour > 23:
            continue
        return f"{hour:02d}{minute:02d}"
    return None


def _merchant_part(store_name: str | None) -> str:
    words = re.findall(r"[A-Za-z0-9&'\-]+", store_name or "")
    cleaned = "".join(
        word[:1].upper() + word[1:] if word.islower() else word for word in words
    )
    cleaned = cleaned.replace("&", "And").replace("'", "").strip("-")
    return cleaned[:60] or "Receipt"


def _date_part(transaction_date: str | None) -> str | None:
    try:
        return date.fromisoformat(str(transaction_date or "")).isoformat()
    except ValueError:
        return None


def named_copy_stem(
    store_name: str | None,
    transaction_date: str | None,
    printed_time: str | None,
) -> str:
    """Build ``Store-YYYY-MM-DD-HHMM`` (date and time only when known)."""

    parts = [_merchant_part(store_name)]
    receipt_date = _date_part(transaction_date)
    parts.append(receipt_date or "undated")
    if receipt_date and printed_time:
        parts.append(printed_time)
    return "-".join(parts)


def _free_path(folder: Path, stem: str, suffix: str) -> Path:
    candidate = folder / f"{stem}{suffix}"
    counter = 2
    while candidate.exists():
        candidate = folder / f"{stem}-{counter}{suffix}"
        counter += 1
    return candidate


def save_named_copies(
    folder: str | Path,
    source_files: list[dict[str, Any]],
    *,
    store_name: str | None,
    transaction_date: str | None,
    printed_time: str | None = None,
) -> list[Path]:
    """Write each original file into ``folder`` with a readable name.

    One file is named ``Store-YYYY-MM-DD-HHMM.jpg``. Several pages get
    ``-page1``, ``-page2`` and so on. An existing file is never overwritten;
    the new copy gets ``-2``, ``-3`` instead.
    """

    target_folder = Path(folder).expanduser()
    target_folder.mkdir(parents=True, exist_ok=True)
    stem = named_copy_stem(store_name, transaction_date, printed_time)
    written: list[Path] = []
    for page, source in enumerate(source_files, start=1):
        data = source.get("data", b"")
        if not isinstance(data, (bytes, bytearray)) or not data:
            continue
        suffix = Path(str(source.get("filename") or "")).suffix.casefold()
        if not re.fullmatch(r"\.[a-z0-9]{1,5}", suffix):
            suffix = ".bin"
        page_stem = stem if len(source_files) == 1 else f"{stem}-page{page}"
        target = _free_path(target_folder, page_stem, suffix)
        with open(target, "xb") as handle:
            handle.write(bytes(data))
        written.append(target)
    return written
