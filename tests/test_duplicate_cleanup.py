"""RL-116: find, mark, dismiss and delete duplicate saved receipts."""

import csv
import io
import sqlite3

import pytest

from receipt_reader.database import (
    delete_receipt,
    export_csv,
    export_personal_finance_csv,
    export_receipt_summary_csv,
    expense_totals,
    get_receipt,
    initialize_database,
    item_price_history,
    list_item_names,
    list_receipts,
    personal_finance_export_warnings,
    save_receipt,
)
from receipt_reader.duplicate_cleanup import (
    dismiss_duplicate_group,
    find_duplicate_groups,
    list_marked_duplicates,
    mark_duplicate,
    unmark_duplicate,
)
from receipt_reader.models import ReceiptItem, blank_receipt


def make_receipt(store="Test Store", date="2026-09-06", total=5.0, items=1, name="Eggs"):
    value = blank_receipt()
    value.store_name = store
    value.transaction_date = date
    value.subtotal, value.tax, value.total = total, 0.0, total
    value.items = [
        ReceiptItem(name=f"{name} {n}" if n else name, quantity=1,
                    line_total=total / items, unit_price=total / items, discount=None)
        for n in range(items)
    ]
    return value


def save(db, receipt, image=None, sources=None, archive=None):
    return save_receipt(
        db, receipt, image_sha256=image, allow_possible_duplicate=True,
        source_files=sources, source_archive_dir=archive,
    )


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "receipts.db"
    initialize_database(path)
    return path


def group_ids(groups):
    return [(group["level"], [r["id"] for r in group["receipts"]]) for group in groups]


def test_same_store_date_total_is_a_possible_group_with_name_variants(db):
    first = save(db, make_receipt(store="HEB"))
    second = save(db, make_receipt(store="H-E-B", items=2))
    save(db, make_receipt(store="HEB", date="2026-09-07"))  # different day

    groups = find_duplicate_groups(db)

    assert group_ids(groups) == [("possible", [first, second])]
    # The fuller record is suggested as the one to keep.
    assert groups[0]["suggested_keep"] == second


def test_same_date_total_with_different_store_is_weak(db):
    first = save(db, make_receipt(store="Rockler"))
    second = save(db, make_receipt(store="The Home Depot"))

    assert group_ids(find_duplicate_groups(db)) == [("weak", [first, second])]


def test_shared_original_photo_is_strong_even_when_details_differ(db, tmp_path):
    archive = tmp_path / "sources"
    photo = [{"filename": "receipt.jpg", "data": b"same photo bytes"}]
    first = save(db, make_receipt(store="Walmart", total=82.52), sources=photo, archive=archive)
    second = save(db, make_receipt(store="Walmart", total=82.25, date="2026-10-11"),
                  sources=photo, archive=archive)

    assert group_ids(find_duplicate_groups(db)) == [("strong", [first, second])]


def test_zero_or_missing_totals_and_dates_are_not_grouped(db):
    save(db, make_receipt(total=0.0))
    save(db, make_receipt(total=0.0))
    save(db, make_receipt(date=None))
    save(db, make_receipt(date=None))

    assert find_duplicate_groups(db) == []


def test_not_duplicates_is_remembered(db):
    first = save(db, make_receipt())
    second = save(db, make_receipt())

    dismiss_duplicate_group(db, [second, first])

    assert find_duplicate_groups(db) == []
    third = save(db, make_receipt())
    # A new copy is still suggested with each of the earlier receipts.
    assert group_ids(find_duplicate_groups(db)) == [("possible", [first, second, third])]


def test_marked_duplicate_is_left_out_of_totals_insights_and_exports(db):
    keep = save(db, make_receipt(name="Eggs"))
    copy = save(db, make_receipt(name="Eggs"))

    mark_duplicate(db, copy, keep)

    assert find_duplicate_groups(db) == []
    assert [row["Amount"] for row in expense_totals(db)] == [5.0]
    assert len(item_price_history(db, "Eggs")) == 1
    assert list_item_names(db) == ["Eggs"]

    itemized = list(csv.DictReader(io.StringIO(export_csv(db))))
    assert {row["receipt_id"] for row in itemized} == {str(keep)}
    summary = list(csv.DictReader(io.StringIO(export_receipt_summary_csv(db))))
    assert [row["receipt_id"] for row in summary] == [str(keep)]
    finance = list(csv.DictReader(io.StringIO(export_personal_finance_csv(db))))
    assert len(finance) == 1
    assert not any("duplicate" in w for w in personal_finance_export_warnings(db))

    # The marked receipt is still saved and labelled.
    assert len(list_receipts(db)) == 2
    assert get_receipt(db, copy)["duplicate_of"] == keep
    assert [row["duplicate_of"] for row in list_marked_duplicates(db)] == [keep]


def test_unmark_counts_the_receipt_again(db):
    keep = save(db, make_receipt())
    copy = save(db, make_receipt())
    mark_duplicate(db, copy, keep)

    unmark_duplicate(db, copy)

    assert sum(row["Amount"] for row in expense_totals(db)) == 10.0
    assert list_marked_duplicates(db) == []
    assert group_ids(find_duplicate_groups(db)) == [("possible", [keep, copy])]


def test_mark_points_at_a_counted_receipt(db):
    first = save(db, make_receipt())
    second = save(db, make_receipt())
    third = save(db, make_receipt())

    mark_duplicate(db, second, first)
    # Keeping a receipt that is itself marked points at the one it copies.
    assert mark_duplicate(db, third, second) == first
    # Keeping a marked copy instead swaps them, and the other marks follow.
    assert mark_duplicate(db, first, third) == third
    marks = {row["id"]: row["duplicate_of"] for row in list_marked_duplicates(db)}
    assert marks == {first: third, second: third}


def test_mark_rejects_self_and_missing_receipts(db):
    first = save(db, make_receipt())
    with pytest.raises(ValueError):
        mark_duplicate(db, first, first)
    with pytest.raises(ValueError):
        mark_duplicate(db, first, 999)


def test_deleting_the_kept_receipt_makes_the_copy_count_again(db, tmp_path):
    keep = save(db, make_receipt())
    copy = save(db, make_receipt())
    mark_duplicate(db, copy, keep)

    delete_receipt(db, keep, source_archive_dir=tmp_path / "sources")

    assert get_receipt(db, copy)["duplicate_of"] is None
    assert sum(row["Amount"] for row in expense_totals(db)) == 5.0


def test_existing_database_gets_the_duplicate_column(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE receipts (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "store_name TEXT NOT NULL, transaction_date TEXT, currency TEXT NOT NULL, "
            "subtotal_cents INTEGER, tax_cents INTEGER, total_cents INTEGER, "
            "confidence REAL NOT NULL, notes_json TEXT NOT NULL, source_filename TEXT, "
            "image_sha256 TEXT, created_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO receipts (store_name, currency, confidence, notes_json, created_at) "
            "VALUES ('Old', 'USD', 1, '[]', '2026-01-01')"
        )

    initialize_database(path)

    assert list_receipts(path)[0]["duplicate_of"] is None


def test_clean_up_section_marks_unmarks_and_deletes(tmp_path, monkeypatch):
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("RECEIPT_DATA_DIR", str(tmp_path))
    path = tmp_path / "receipts.db"
    initialize_database(path)
    first = save(path, make_receipt(store="HEB"))
    second = save(path, make_receipt(store="H-E-B", items=2))
    app_path = Path(__file__).parents[1] / "app.py"

    def button(app, label):
        return next(b for b in app.button if b.label == label)

    app = AppTest.from_file(app_path, default_timeout=30).run()
    button(app, "Scan for duplicates").click().run()
    assert not app.exception
    keep = next(r for r in app.radio if r.label == "Keep which receipt?")
    assert keep.value == second  # fuller receipt suggested

    button(app, f"Mark RL-{first:06d} as duplicate").click().run()
    assert not app.exception
    assert get_receipt(path, first)["duplicate_of"] == second
    assert any("No likely duplicates" in s.value for s in app.success)

    button(app, "Unmark duplicate").click().run()
    assert not app.exception
    assert get_receipt(path, first)["duplicate_of"] is None

    delete = button(app, f"Delete RL-{first:06d}")
    assert delete.disabled
    next(
        c for c in app.checkbox if c.label.startswith(f"I understand and want to permanently delete RL-{first:06d}")
    ).check().run()
    button(app, f"Delete RL-{first:06d}").click().run()
    assert not app.exception
    assert [row["id"] for row in list_receipts(path)] == [second]
