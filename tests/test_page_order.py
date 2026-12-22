"""Ordering several images of one receipt from their content (RL-125)."""

from __future__ import annotations

from receipt_reader.local_ocr import OcrLine, OcrResult
from receipt_reader.local_pipeline import process_receipt_pages_locally
from receipt_reader.page_order import order_pages


def _page(*texts: str) -> list[OcrLine]:
    return [OcrLine(text, 0.98, (10, 40 * i, 400, 40 * i + 30)) for i, text in enumerate(texts)]


# A paper receipt photographed in three overlapping parts.
TOP = _page(
    "SAMPLE MARKET",
    "123 MAIN ST",
    "SAN ANTONIO, TX 78200",
    "(210) 555-0100",
    "ORGANIC BANANAS 1.29",
    "WHOLE MILK GALLON 3.49",
    "SOURDOUGH BREAD 4.99",
)
MIDDLE = _page(
    "WHOLE MILK GALLON 3.49",
    "SOURDOUGH BREAD 4.99",
    "LARGE BROWN EGGS 18CT 4.82",
    "CHEDDAR CHEESE BLOCK 3.12",
    "GROUND COFFEE 12OZ 8.97",
)
BOTTOM = _page(
    "CHEDDAR CHEESE BLOCK 3.12",
    "GROUND COFFEE 12OZ 8.97",
    "PAPER TOWELS 6 ROLL 7.48",
    "SUBTOTAL 34.16",
    "TAX 0.62",
    "TOTAL 34.78",
)


def _read(pages: list[list[OcrLine]], monkeypatch):
    results = {bytes([i]): OcrResult(lines=tuple(p), engine="test OCR") for i, p in enumerate(pages)}
    monkeypatch.setattr(
        "receipt_reader.local_pipeline.extract_text_locally",
        lambda image_bytes, language="en": results[image_bytes],
    )
    return process_receipt_pages_locally([bytes([i]) for i in range(len(pages))])


def test_overlapping_parts_are_chained_from_start_to_end() -> None:
    order = order_pages([BOTTOM, TOP, MIDDLE])

    assert order.order == (1, 2, 0)
    assert order.changed
    assert {key: len(rows) for key, rows in order.overlaps.items()} == {(1, 2): 2, (2, 0): 2}


def test_scrambled_paper_receipt_reads_once_without_doubled_rows(monkeypatch) -> None:
    receipt = _read([MIDDLE, BOTTOM, TOP], monkeypatch).parsed.receipt

    assert [item.line_total for item in receipt.items] == [1.29, 3.49, 4.99, 4.82, 3.12, 8.97, 7.48]
    assert round(sum(item.line_total for item in receipt.items), 2) == receipt.subtotal == 34.16
    assert receipt.total == 34.78
    assert any("different order by matching their content" in note for note in receipt.notes)


def test_pages_already_in_order_are_left_alone(monkeypatch) -> None:
    assert not order_pages([TOP, MIDDLE, BOTTOM]).changed
    receipt = _read([TOP, MIDDLE, BOTTOM], monkeypatch).parsed.receipt
    assert not any("different order" in note for note in receipt.notes)


def test_short_generic_rows_do_not_link_pages() -> None:
    first = _page("SHOP", "APPLES 2.00", "Qty 1", "Qty 2")
    second = _page("Qty 1", "Qty 2", "PEARS 3.00", "TOTAL 5.00")

    assert order_pages([first, second]).overlaps == {}


def test_screenshots_without_overlap_use_start_end_and_clock() -> None:
    def shot(clock: str, *rows: str) -> list[OcrLine]:
        return _page(f"{clock} ll 13", "Dec 08, 2026 order $9.89", *rows)

    start = shot("11:29", "4 items delivered", "Steak, Choice Beef $15.69", "Qty 1", "Review item +Add")
    middle = shot("11:29", "Half & Half, 32 fl oz $2.54", "Qty 1", "Review item +Add")
    later = shot("11:30", "Peanut Butter, 16.3 oz $2.98", "Qty 1", "Review item +Add")
    survey = shot("11:30", "Lemons $4.00", "Qty 8", "How was your InHome delivery experienc...")
    summary = shot("11:52", "Payment method", "Subtotal $25.21", "Taxes $0.00", "Total $25.21")

    order = order_pages([summary, survey, later, start, middle])

    assert order.order == (3, 4, 2, 1, 0)


def test_overlap_below_the_phone_status_bar_is_removed_once(monkeypatch) -> None:
    first = _page(
        "11:29 ll 13", "Dec 08, 2026 order $9.89", "4 items delivered",
        "Great Value Half & Half, 32 fl oz $2.54", "Qty 1", "Review item +Add",
        "Marketside Brown Eggs, 18 Count $4.82", "Qty 1",
    )
    second = _page(
        "11:30 ll 12", "Dec 08, 2026 order $9.89",
        "Marketside Brown Eggs, 18 Count $4.82", "Qty 1", "Review item +Add",
        "Fresh Bulk Yellow Lemons $4.00", "Qty 8", "Review item +Add",
    )
    third = _page(
        "11:31 ll 12", "Dec 08, 2026 order $9.89", "Payment method",
        "Items (3) $11.36", "Subtotal $11.36", "Taxes $0.00", "Total $11.36",
    )

    receipt = _read([first, second, third], monkeypatch).parsed.receipt

    assert [item.line_total for item in receipt.items] == [2.54, 4.82, 4.00]
    assert receipt.subtotal == 11.36
