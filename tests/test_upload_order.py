"""Reading order for several screenshots of one receipt (RL-124)."""

from __future__ import annotations

from io import BytesIO

from PIL import Image

from receipt_reader.local_ocr import OcrLine
from receipt_reader.parser import parse_receipt
from receipt_reader.upload_order import BY_NAME, BY_PICK, BY_TIME, receipt_upload_order


def _png(taken: str | None = None) -> bytes:
    image = Image.new("RGB", (4, 4), "white")
    exif = Image.Exif()
    if taken:
        exif[306] = taken
    out = BytesIO()
    image.save(out, format="PNG", exif=exif.tobytes())
    return out.getvalue()


def test_iphone_screenshots_are_sorted_by_file_number() -> None:
    names = ["IMG_9890.png", "IMG_9887.png", "IMG_9884.png", "IMG_9881.png", "IMG_9894.png"]
    order = receipt_upload_order([(name, _png()) for name in names])

    assert order.method == BY_NAME
    assert [names[i] for i in order.order] == [
        "IMG_9881.png", "IMG_9884.png", "IMG_9887.png", "IMG_9890.png", "IMG_9894.png",
    ]
    assert order.changed


def test_numbers_are_compared_as_numbers_not_text() -> None:
    names = ["IMG_10.png", "IMG_9.png", "IMG_100.png"]
    order = receipt_upload_order([(name, _png()) for name in names])

    assert [names[i] for i in order.order] == ["IMG_9.png", "IMG_10.png", "IMG_100.png"]


def test_time_taken_is_used_when_names_have_no_number() -> None:
    files = [
        ("image.png", _png("2026:12:12 23:30:01")),
        ("photo.png", _png("2026:12:12 23:29:37")),
    ]
    order = receipt_upload_order(files)

    assert order.method == BY_TIME
    assert order.order == (1, 0)


def test_picked_order_is_kept_when_neither_name_nor_time_helps() -> None:
    files = [("image.png", _png()), ("image.jpg", _png("2026:12:12 23:29:37"))]

    assert receipt_upload_order(files).method == BY_PICK
    assert not receipt_upload_order(files).changed


def test_already_ordered_and_single_uploads_are_unchanged() -> None:
    assert not receipt_upload_order([("IMG_1.png", _png()), ("IMG_2.png", _png())]).changed
    assert receipt_upload_order([("IMG_2.png", _png())]).order == (0,)
    assert receipt_upload_order([("b.pdf", b"%PDF"), ("a.pdf", b"%PDF")]).method == BY_PICK


def test_order_page_read_out_of_order_still_keeps_products_after_the_summary() -> None:
    rows = [
        "Dec 08, 2026 order $9.89",
        "Fresh Bulk Yellow Lemons $4.00",
        "Qty 1",
        "Review item +Add",
        "How was your InHome delivery experienc...",
        "Start a return for refund or replacement >",
        "Dec 08, 2026 order $9.89",
        "Great Value Half & Half, 32 fl oz $2.54",
        "Qty 1",
        "Review item +Add",
        "Dec 08, 2026 order $9.89",
        "Payment method",
        "Ending in [REDACTED PAYMENT NUMBER] $6.81",
        "Items (2) $6.54",
        "Subtotal $6.54",
        "Taxes $0.27",
        "Total $6.81",
    ]
    receipt = parse_receipt([OcrLine(text, 0.98) for text in rows]).receipt

    assert sorted(item.line_total for item in receipt.items) == [2.54, 4.00]
    assert (receipt.subtotal, receipt.tax, receipt.total) == (6.54, 0.27, 6.81)
