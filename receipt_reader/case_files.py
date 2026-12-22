"""Talli's Case Files: a folder TalliUpper reads receipts from by itself (RL-114).

The user saves or copies receipt photos and PDFs into one folder (by default
``Documents\\TalliUpper Case Files``). While TalliUpper is running, a small
background thread checks that folder about every 30 seconds. Each new file
becomes one durable local OCR job (``receipt_reader.jobs``), the same job a
"Read receipt" click creates, so the receipt waits as "read, pending review"
in the Unfinished receipts list until the user resumes, verifies and saves it.

Files are never deleted. After pickup a file moves into a subfolder:

* ``Read``           - picked up; its review is waiting or done.
* ``Could not read`` - not a usable image/PDF, or OCR failed. Move it back to
  the main folder to try again.
* ``Already saved``  - the exact same image is already a saved receipt.

A file that is already waiting for review (same image) is left where it is
and skipped, so nothing is read twice.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from .image_utils import InvalidImageError, prepare_receipt_image, prepared_pages_hash
from .jobs import (
    ORIGIN_CASE_FILES,
    count_jobs_by_origin,
    create_local_receipt_job,
    find_open_job_for_image,
    list_failed_jobs_with_files,
    set_job_origin_path,
    submit_local_receipt_job,
)
from .pdf_utils import pdf_page_count, render_pdf_page

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".pdf"}
MEDIA_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".pdf": "application/pdf",
}
READ_FOLDER = "Read"
COULD_NOT_READ_FOLDER = "Could not read"
ALREADY_SAVED_FOLDER = "Already saved"
SCAN_INTERVAL_SECONDS = 30
# A file counts as finished copying when its size and modified time did not
# change between two checks, or it has not been touched for this long.
SETTLED_AGE_SECONDS = 60
MAX_PDF_PAGES = 12
MAX_FILE_BYTES = 50 * 1024 * 1024


@dataclass
class ScanResult:
    queued: list[str] = field(default_factory=list)
    already_saved: list[str] = field(default_factory=list)
    already_waiting: list[str] = field(default_factory=list)
    could_not_read: list[str] = field(default_factory=list)
    still_copying: list[str] = field(default_factory=list)


@dataclass
class WatcherStatus:
    folder: str = ""
    enabled: bool = True
    last_check: str | None = None  # UTC ISO time of the last finished check
    last_error: str | None = None
    last_result: ScanResult | None = None


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _terminal(stage: str, message: str) -> None:
    timestamp = time.strftime("%H:%M:%S")
    print(f"[TalliUpper {timestamp}] CASE FILES | {stage:<9} {message}", flush=True)


def ensure_case_files_folder(folder: str | Path) -> Path:
    """Create the folder (and nothing else) if it is missing."""

    path = Path(folder).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


def unique_destination(folder: Path, name: str) -> Path:
    """``folder/name``, or ``name-2``, ``name-3``... if that file exists."""

    candidate = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    counter = 2
    while candidate.exists():
        candidate = folder / f"{stem}-{counter}{suffix}"
        counter += 1
    return candidate


def move_into(path: Path, subfolder: str) -> Path:
    """Move a file into a subfolder of its own folder; never overwrites."""

    target_folder = path.parent / subfolder
    target_folder.mkdir(parents=True, exist_ok=True)
    destination = unique_destination(target_folder, path.name)
    path.replace(destination)
    return destination


def candidate_files(folder: Path) -> list[Path]:
    """Receipt files directly in the folder (subfolders are not searched)."""

    try:
        entries = list(folder.iterdir())
    except OSError:
        return []
    files: list[tuple[float, str, Path]] = []
    for entry in entries:
        if entry.suffix.casefold() not in SUPPORTED_EXTENSIONS or entry.name.startswith((".", "~$")):
            continue
        try:
            if entry.is_file():
                files.append((entry.stat().st_mtime, entry.name, entry))
        except OSError:  # removed or locked between listing and checking
            continue
    return [entry for _, _, entry in sorted(files)]


def prepare_file_pages(path: Path, data: bytes) -> list[bytes]:
    """Prepared JPEG pages for one receipt file (all PDF pages, in order)."""

    if not data:
        raise InvalidImageError("The file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise InvalidImageError("The file is larger than 50 MB.")
    if path.suffix.casefold() == ".pdf":
        page_count = pdf_page_count(data)
        if page_count > MAX_PDF_PAGES:
            raise InvalidImageError(
                f"The PDF has {page_count} pages; use Upload to pick the pages to read."
            )
        raw_pages = [render_pdf_page(data, number) for number in range(1, page_count + 1)]
    else:
        raw_pages = [data]
    return [prepare_receipt_image(page)[0] for page in raw_pages]


def _saved_receipt_with_image(database_path: str | Path, image_hash: str) -> int | None:
    try:
        with sqlite3.connect(database_path, timeout=30) as connection:
            row = connection.execute(
                "SELECT id FROM receipts WHERE image_sha256 = ? ORDER BY id LIMIT 1",
                (image_hash,),
            ).fetchone()
    except sqlite3.OperationalError:  # no receipts table yet
        return None
    return int(row[0]) if row else None


def _is_settled(path: Path, seen: dict[str, tuple[int, float]], now: float) -> bool:
    stat = path.stat()
    signature = (stat.st_size, stat.st_mtime)
    previous = seen.get(str(path))
    seen[str(path)] = signature
    if stat.st_size == 0:
        return False
    if now - stat.st_mtime >= SETTLED_AGE_SECONDS:
        return True
    return previous == signature


def move_failed_reads(database_path: str | Path) -> list[str]:
    """Move files whose OCR job failed from ``Read`` to ``Could not read``."""

    moved: list[str] = []
    for job in list_failed_jobs_with_files(database_path, ORIGIN_CASE_FILES):
        path = Path(str(job["origin_path"]))
        if path.exists():
            try:
                target_folder = path.parent.parent / COULD_NOT_READ_FOLDER
                target_folder.mkdir(parents=True, exist_ok=True)
                destination = unique_destination(target_folder, path.name)
                path.replace(destination)
                moved.append(destination.name)
                _terminal("FAILED", f"{destination.name} moved to '{COULD_NOT_READ_FOLDER}'.")
            except OSError as exc:
                _terminal("WARNING", f"Could not move {path.name}: {exc}")
                continue
        # Clear the path so this job is handled once.
        set_job_origin_path(database_path, str(job["id"]), None)
    return moved


def scan_case_files(
    database_path: str | Path,
    folder: str | Path,
    *,
    language: str = "en",
    seen: dict[str, tuple[int, float]] | None = None,
    ready: set[str] | None = None,
    now: float | None = None,
    submit: Callable[[str | Path, str], Any] = submit_local_receipt_job,
) -> ScanResult:
    """Check the folder once and queue every settled new receipt file.

    ``seen`` keeps file sizes between checks, so a half-copied file is left
    for the next check. Paths in ``ready`` (e.g. just written by "Add to Case
    Files") are taken at once.
    """

    result = ScanResult()
    root = ensure_case_files_folder(folder)
    seen = {} if seen is None else seen
    ready = ready or set()
    now = time.time() if now is None else now
    move_failed_reads(database_path)
    for path in candidate_files(root):
        try:
            if str(path) not in ready and not _is_settled(path, seen, now):
                result.still_copying.append(path.name)
                continue
            data = path.read_bytes()
        except OSError:
            # Locked by the program still writing it; try again next check.
            result.still_copying.append(path.name)
            continue
        seen.pop(str(path), None)
        try:
            pages = prepare_file_pages(path, data)
        except InvalidImageError as exc:
            _move_quietly(path, COULD_NOT_READ_FOLDER)
            result.could_not_read.append(path.name)
            _terminal("SKIPPED", f"{path.name}: {exc}")
            continue
        image_hash = prepared_pages_hash(pages)
        saved_id = _saved_receipt_with_image(database_path, image_hash)
        if saved_id is not None:
            _move_quietly(path, ALREADY_SAVED_FOLDER)
            result.already_saved.append(path.name)
            _terminal("DUPLICATE", f"{path.name} is already saved as RL-{saved_id:06d}.")
            continue
        if find_open_job_for_image(database_path, image_hash) is not None:
            result.already_waiting.append(path.name)
            continue
        try:
            destination = move_into(path, READ_FOLDER)
        except OSError:
            result.still_copying.append(path.name)
            continue
        job_id, created = create_local_receipt_job(
            database_path,
            image_hash=image_hash,
            prepared_pages=pages,
            language=language,
            source_files=[
                {
                    "filename": path.name,
                    "media_type": MEDIA_TYPES.get(path.suffix.casefold(), "application/octet-stream"),
                    "data": data,
                }
            ],
            origin=ORIGIN_CASE_FILES,
            origin_path=str(destination),
        )
        if created:
            submit(database_path, job_id)
            result.queued.append(path.name)
            _terminal("QUEUED", f"{path.name} -> job {job_id[:8]}.")
    return result


def _move_quietly(path: Path, subfolder: str) -> None:
    try:
        move_into(path, subfolder)
    except OSError as exc:
        _terminal("WARNING", f"Could not move {path.name}: {exc}")


def add_files_to_case_files(
    folder: str | Path, files: list[tuple[str, bytes]]
) -> list[Path]:
    """Write uploaded files into the folder ("Add to Case Files").

    Each file is written under a temporary hidden name, then renamed, so the
    watcher never sees a half-written file.
    """

    root = ensure_case_files_folder(folder)
    written: list[Path] = []
    for name, data in files:
        safe_name = Path(name).name or "receipt.jpg"
        if Path(safe_name).suffix.casefold() not in SUPPORTED_EXTENSIONS:
            raise InvalidImageError(f"{safe_name}: this file type can't be read.")
        destination = unique_destination(root, safe_name)
        temporary = root / f".{destination.name}.part"
        temporary.write_bytes(data)
        temporary.replace(destination)
        written.append(destination)
    return written


def case_files_counts(database_path: str | Path) -> dict[str, int]:
    """How many Case Files receipts are being read and waiting for review."""

    return count_jobs_by_origin(database_path, ORIGIN_CASE_FILES)


class CaseFilesWatcher:
    """One background thread per TalliUpper server that checks the folder."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = database_path
        self.status = WatcherStatus()
        self._settings: dict[str, Any] = {"folder": "", "enabled": False, "language": "en"}
        self._seen: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def configure(self, *, folder: str | Path, enabled: bool, language: str = "en") -> None:
        with self._lock:
            changed = str(folder) != self._settings["folder"] or enabled != self._settings["enabled"]
            self._settings = {"folder": str(folder), "enabled": bool(enabled), "language": language}
            self.status.folder = str(folder)
            self.status.enabled = bool(enabled)
        if changed:
            self._wake.set()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(
                target=self._run, name="talliupper-case-files", daemon=True
            )
            self._thread.start()

    def check_now(self, ready: set[str] | None = None) -> ScanResult | None:
        """Run one check right away (used after "Add to Case Files")."""

        with self._lock:
            settings = dict(self._settings)
        if not settings["enabled"] or not settings["folder"]:
            return None
        return self._check(settings, ready=ready)

    def _check(self, settings: dict[str, Any], ready: set[str] | None = None) -> ScanResult | None:
        try:
            result = scan_case_files(
                self.database_path,
                settings["folder"],
                language=settings["language"],
                seen=self._seen,
                ready=ready,
            )
        except Exception as exc:  # keep the thread alive; show the error
            self.status.last_error = f"{type(exc).__name__}: {exc}"
            _terminal("ERROR", self.status.last_error)
            return None
        self.status.last_error = None
        self.status.last_result = result
        self.status.last_check = _now_iso()
        return result

    def _run(self) -> None:
        while True:
            with self._lock:
                settings = dict(self._settings)
            if settings["enabled"] and settings["folder"]:
                self._check(settings)
            self._wake.wait(SCAN_INTERVAL_SECONDS)
            self._wake.clear()


_WATCHERS: dict[str, CaseFilesWatcher] = {}
_WATCHERS_LOCK = threading.Lock()


def get_case_files_watcher(database_path: str | Path) -> CaseFilesWatcher:
    """The single watcher for this database, created on first use."""

    key = str(Path(database_path).resolve())
    with _WATCHERS_LOCK:
        watcher = _WATCHERS.get(key)
        if watcher is None:
            watcher = CaseFilesWatcher(database_path)
            _WATCHERS[key] = watcher
        return watcher
