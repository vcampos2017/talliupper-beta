"""Find, mark and clean up duplicate saved receipts (RL-116).

Nothing here deletes data. Scanning only reads the database; marking a receipt
as a duplicate keeps every row and file but leaves the receipt out of totals,
item insights and exports. Deleting still goes through ``delete_receipt`` after
the user confirms it in the app.

Matching is general and never store-specific:

* strong: the receipts share an original image (same SHA-256)
* possible: same merchant (letters and digits only), date, currency and total
* weak: same date, currency and total, but the merchant names differ, which
  catches misread or differently written store names
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from typing import Any

from .database import connect

MATCH_LEVELS = ("strong", "possible", "weak")
MATCH_LEVEL_LABELS = {
    "strong": "Same photo",
    "possible": "Same store, date and total",
    "weak": "Same date and total, different store name",
}


def _merchant_key(store_name: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", str(store_name or "").casefold())


def _reference(receipt_id: int) -> str:
    return f"RL-{int(receipt_id):06d}"


def _pair(first: int, second: int) -> tuple[int, int]:
    return (first, second) if first < second else (second, first)


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[int, int] = {}

    def find(self, value: int) -> int:
        self.parent.setdefault(value, value)
        while self.parent[value] != value:
            self.parent[value] = self.parent[self.parent[value]]
            value = self.parent[value]
        return value

    def union(self, first: int, second: int) -> None:
        self.parent[self.find(first)] = self.find(second)


def _keep_score(receipt: dict[str, Any]) -> tuple:
    """Prefer the fuller, most recently edited record."""

    return (
        receipt["items"],
        receipt["source_files"],
        receipt["updated_at"] or receipt["created_at"] or "",
        receipt["id"],
    )


def find_duplicate_groups(database_path: str | Path) -> list[dict[str, Any]]:
    """Return groups of saved receipts that look like the same purchase.

    Receipts already marked as duplicates are skipped, and pairs the user said
    are not duplicates are never suggested again.
    """

    with connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT
                r.id, r.store_name, r.transaction_date, r.total_cents,
                UPPER(COALESCE(NULLIF(TRIM(r.currency), ''), 'USD')) AS currency,
                r.image_sha256, r.created_at, r.updated_at,
                (SELECT COUNT(*) FROM receipt_items AS i
                 WHERE i.receipt_id = r.id) AS item_count,
                (SELECT COUNT(*) FROM receipt_sources AS s
                 WHERE s.receipt_id = r.id) AS source_count
            FROM receipts AS r
            WHERE r.duplicate_of IS NULL
            ORDER BY r.id
            """
        ).fetchall()
        source_hashes = connection.execute(
            """
            SELECT s.receipt_id, s.sha256
            FROM receipt_sources AS s
            JOIN receipts AS r ON r.id = s.receipt_id
            WHERE r.duplicate_of IS NULL
            """
        ).fetchall()
        dismissed = {
            (int(row[0]), int(row[1]))
            for row in connection.execute(
                "SELECT first_receipt_id, second_receipt_id FROM duplicate_dismissals"
            )
        }

    receipts: dict[int, dict[str, Any]] = {}
    hashes: dict[int, set[str]] = {}
    for row in rows:
        receipt_id = int(row["id"])
        receipts[receipt_id] = {
            "id": receipt_id,
            "reference": _reference(receipt_id),
            "store": row["store_name"],
            "date": row["transaction_date"],
            "total": None if row["total_cents"] is None else row["total_cents"] / 100,
            "currency": row["currency"],
            "items": int(row["item_count"]),
            "source_files": int(row["source_count"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "_total_cents": row["total_cents"],
        }
        if row["image_sha256"]:
            hashes.setdefault(receipt_id, set()).add(str(row["image_sha256"]))
    for row in source_hashes:
        hashes.setdefault(int(row["receipt_id"]), set()).add(str(row["sha256"]))

    # Best level found for each pair of receipts.
    pair_levels: dict[tuple[int, int], str] = {}

    def add_pairs(ids: list[int], level: str) -> None:
        for first, second in combinations(sorted(set(ids)), 2):
            pair = _pair(first, second)
            if pair in dismissed or pair in pair_levels:
                continue
            pair_levels[pair] = level

    by_hash: dict[str, list[int]] = {}
    for receipt_id, receipt_hashes in hashes.items():
        for value in receipt_hashes:
            by_hash.setdefault(value, []).append(receipt_id)
    for ids in by_hash.values():
        add_pairs(ids, "strong")

    by_transaction: dict[tuple, list[int]] = {}
    for receipt in receipts.values():
        if not receipt["date"] or receipt["_total_cents"] is None:
            continue
        if receipt["_total_cents"] == 0:
            continue
        key = (receipt["date"], receipt["currency"], receipt["_total_cents"])
        by_transaction.setdefault(key, []).append(receipt["id"])
    for ids in by_transaction.values():
        by_merchant: dict[str, list[int]] = {}
        for receipt_id in ids:
            merchant = _merchant_key(receipts[receipt_id]["store"])
            if merchant:
                by_merchant.setdefault(merchant, []).append(receipt_id)
        for same_merchant in by_merchant.values():
            add_pairs(same_merchant, "possible")
        add_pairs(ids, "weak")

    groups: list[dict[str, Any]] = []
    for level in MATCH_LEVELS:
        finder = _UnionFind()
        for (first, second), pair_level in pair_levels.items():
            if pair_level == level:
                finder.union(first, second)
        members: dict[int, list[int]] = {}
        for receipt_id in list(finder.parent):
            members.setdefault(finder.find(receipt_id), []).append(receipt_id)
        for ids in members.values():
            if len(ids) < 2:
                continue
            group_receipts = [
                {key: value for key, value in receipts[receipt_id].items()
                 if not key.startswith("_")}
                for receipt_id in sorted(ids)
            ]
            keep = max(group_receipts, key=_keep_score)
            groups.append(
                {
                    "level": level,
                    "reason": MATCH_LEVEL_LABELS[level],
                    "receipts": group_receipts,
                    "suggested_keep": keep["id"],
                }
            )
    groups.sort(
        key=lambda group: (
            MATCH_LEVELS.index(group["level"]),
            group["receipts"][0]["date"] or "",
            group["receipts"][0]["id"],
        )
    )
    return groups


def mark_duplicate(
    database_path: str | Path, receipt_id: int, keep_id: int
) -> int:
    """Mark ``receipt_id`` as a duplicate of ``keep_id``; returns the kept id.

    If ``keep_id`` is itself marked, the mark points at the receipt it
    duplicates, so every duplicate always points at a counted receipt. If
    ``keep_id`` was marked as a duplicate of ``receipt_id``, the two swap.
    """

    receipt_id, keep_id = int(receipt_id), int(keep_id)
    with connect(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        found = {
            int(row["id"]): row["duplicate_of"]
            for row in connection.execute(
                "SELECT id, duplicate_of FROM receipts WHERE id IN (?, ?)",
                (receipt_id, keep_id),
            )
        }
        if receipt_id not in found or keep_id not in found:
            raise ValueError("One of the selected receipts no longer exists.")
        if keep_id == receipt_id:
            raise ValueError("A receipt cannot be a duplicate of itself.")
        now = datetime.now(UTC).isoformat(timespec="seconds")
        if found[keep_id] is not None and int(found[keep_id]) == receipt_id:
            # The user now prefers the copy: it becomes the counted receipt.
            connection.execute(
                "UPDATE receipts SET duplicate_of = NULL, updated_at = ? WHERE id = ?",
                (now, keep_id),
            )
        elif found[keep_id] is not None:
            keep_id = int(found[keep_id])
        connection.execute(
            "UPDATE receipts SET duplicate_of = ?, updated_at = ? WHERE id = ?",
            (keep_id, now, receipt_id),
        )
        # Receipts that pointed at this one now point at the kept receipt.
        connection.execute(
            "UPDATE receipts SET duplicate_of = ? WHERE duplicate_of = ?",
            (keep_id, receipt_id),
        )
        connection.commit()
    return keep_id


def unmark_duplicate(database_path: str | Path, receipt_id: int) -> None:
    """Count a receipt again in totals, insights and exports."""

    with connect(database_path) as connection:
        result = connection.execute(
            "UPDATE receipts SET duplicate_of = NULL, updated_at = ? WHERE id = ?",
            (datetime.now(UTC).isoformat(timespec="seconds"), int(receipt_id)),
        )
        if result.rowcount != 1:
            raise ValueError("The selected receipt no longer exists.")


def dismiss_duplicate_group(
    database_path: str | Path, receipt_ids: list[int]
) -> None:
    """Remember that these receipts are separate purchases."""

    ids = sorted({int(receipt_id) for receipt_id in receipt_ids})
    if len(ids) < 2:
        return
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with connect(database_path) as connection:
        connection.executemany(
            "INSERT OR IGNORE INTO duplicate_dismissals "
            "(first_receipt_id, second_receipt_id, created_at) VALUES (?, ?, ?)",
            [(first, second, now) for first, second in combinations(ids, 2)],
        )


def list_marked_duplicates(database_path: str | Path) -> list[dict[str, Any]]:
    """Return receipts marked as duplicates, with the receipt each one copies."""

    with connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT r.id, r.store_name, r.transaction_date, r.total_cents,
                   r.currency, r.duplicate_of,
                   (SELECT COUNT(*) FROM receipt_items AS i
                    WHERE i.receipt_id = r.id) AS item_count
            FROM receipts AS r
            WHERE r.duplicate_of IS NOT NULL
            ORDER BY r.id
            """
        ).fetchall()
    return [
        {
            "id": int(row["id"]),
            "reference": _reference(row["id"]),
            "store": row["store_name"],
            "date": row["transaction_date"],
            "total": None if row["total_cents"] is None else row["total_cents"] / 100,
            "currency": row["currency"],
            "items": int(row["item_count"]),
            "duplicate_of": int(row["duplicate_of"]),
            "duplicate_of_reference": _reference(row["duplicate_of"]),
        }
        for row in rows
    ]
