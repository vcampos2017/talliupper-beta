"""Costco warehouse receipt: coupons, quantity rows, A tax flag, barcode date."""

from __future__ import annotations

from receipt_reader.local_ocr import OcrLine
from receipt_reader.parser import parse_receipt
from receipt_reader.vendors import vendor_profile_for


def _receipt(*, with_name: bool = True) -> list[OcrLine]:
    """OCR of the 12/06/2026 Costco receipt (store #123), member data masked."""

    rows = [
        "OSTCO" if with_name else "main Plaza",
        "main Plaza #123",
        "San Antonio, TX 78200",
        "1849333 TC MUFFIN 6.99",
        "E 1935088 PET THROW 19.99 A",  # the muffin's E, joined by a skewed photo
        "0000000000/1935088 5.00-A",
        "1935088 PET THROW 19.99 A",
        "0000000000 7 /1935088 5.00-A",
        "E 1199652 BUTER CROISS 5.99",
        "E 1474179 VTY DANISH 11.99",
        "4@9.99",
        "2104190 27G BIN/LID 39.96 A",
        "1935088PET THROW 19.99A",
        "0000000000/ 5//1935088 5.00-A",
        "1935088 PET THROW 19.99 A",
        "0000000000/1935088 5.00-A",
        "1935088 PET THROW 19.99A",
        "0000000000/1935088 5.00-A",
        "SUBTOTAL 139.88",
        "TAX 9.48",
        "**** TOTAL 149.36",
        "CREDIT CARD 149.36",
        "CHANGE 0.00",
        "A 8.25% TAX 9.48",
        "TOTAL TAX 9.48",
        "TOTAL NUMBER R OF ITEMS SOLD 厦 12",
        "INSTANT SAVINGS $25.00",
        "21012300202782612061514",
        "Thank Please Come Again",
    ]
    return [OcrLine(text, 0.98) for text in rows]


def test_items_balance_to_the_printed_subtotal() -> None:
    receipt = parse_receipt(_receipt()).receipt

    assert receipt.store_name == "Costco"
    assert len(receipt.items) == 9
    assert round(sum(item.line_total for item in receipt.items), 2) == receipt.subtotal == 139.88
    assert receipt.tax == 9.48
    assert receipt.total == 149.36


def test_coupon_rows_discount_the_product_they_name() -> None:
    receipt = parse_receipt(_receipt()).receipt
    throws = [item for item in receipt.items if item.name == "PET THROW"]

    assert len(throws) == 5
    assert all((t.unit_price, t.discount, t.line_total) == (19.99, 5.0, 14.99) for t in throws)


def test_quantity_row_above_an_item_sets_its_quantity() -> None:
    receipt = parse_receipt(_receipt()).receipt
    bins = next(item for item in receipt.items if item.name == "27G BIN/LID")

    assert (bins.quantity, bins.unit_price, bins.line_total) == (4.0, 9.99, 39.96)
    assert sum(item.quantity for item in receipt.items) == 12  # ITEMS SOLD 12


def test_names_drop_item_numbers_and_e_and_a_means_taxed() -> None:
    receipt = parse_receipt(_receipt()).receipt

    assert [item.name for item in receipt.items[:5]] == [
        "TC MUFFIN", "PET THROW", "PET THROW", "BUTER CROISS", "VTY DANISH",
    ]
    taxed = {item.name for item in receipt.items if item.tax_marker == "T"}
    assert taxed == {"PET THROW", "27G BIN/LID"}
    assert receipt.items[0].tax_marker is None


def test_date_comes_from_the_barcode_when_the_date_line_was_not_read() -> None:
    assert parse_receipt(_receipt()).receipt.transaction_date == "2026-12-06"


def test_detected_from_layout_when_logo_is_unread() -> None:
    profile = vendor_profile_for(_receipt(with_name=False))
    assert profile is not None and profile.name == "Costco"


def test_other_stores_do_not_use_the_costco_profile() -> None:
    walmart = [OcrLine(text, 0.99) for text in [
        "WALMART",
        "GV HALF HALF 007874235187 F 2.54 N",
        "SUBTOTAL 2.54",
        "TOTAL 2.54",
        "# ITEMS SOLD 1",
    ]]
    profile = vendor_profile_for(walmart)
    assert profile is None or profile.name != "Costco"


def _tilted_photo() -> list[OcrLine]:
    """Second photo of the same receipt: logo and INSTANT SAVINGS unread,
    coupon slashes garbled ("/1|935088", "11935088")."""

    rows = [
        "main Plaza #123",
        "100 Main Street",
        "San Antonio, TX 78200",
        "09 Member 000000000000",
        "E 1849333 TC MUFFIN 6.99",
        "1935088 PET THROW 19.99A",
        "0000398906/1|935088 5.00-A",
        "1935088 PET THROW 19.99 A",
        "0000398906 11935088 5.00-A",
        "E 1199652 BUTER CROISS 5.99",
        "E 1474179 VTY DANISH 11.99",
        "4 @ 9.99",
        "2104190 27G BIN/LID 39.96 A",
        "1935088PET THROW 19.99A",
        "0000398906//1935088 5.00-A",
        "1935088 PET THROW 19.99 A",
        "000039890/1935088 5.00-A",
        "1935088 PET THROW 19.99A",
        "0000398906/1935088 5.00-A",
        "SUBTOTAL 139.88",
        "TAX 9.48",
        "** 1 TOTAL 149.36",
        "aute Pin CREDIT CARD 149.36",
        "CHANGE 0.00",
        "A 8.25% TAX 9.48",
        "TOTAL TAX 9.48",
        "ITEMS SOLD - 12",
        "$25.00",
        "*SEASONS GREETINGS & HAPPY HOLIDAYS* 2",
    ]
    return [OcrLine(text, 0.98) for text in rows]


def test_tilted_photo_without_logo_still_balances() -> None:
    result = parse_receipt(_tilted_photo())
    receipt = result.receipt

    assert receipt.store_name == "Costco"
    assert len(receipt.items) == 9
    assert round(sum(item.line_total for item in receipt.items), 2) == 139.88
    assert receipt.tax == 9.48 and receipt.total == 149.36
    assert sum(item.quantity for item in receipt.items) == 12
    assert receipt.items[0].name == "TC MUFFIN"
    count = next(d for d in result.decisions if d.text == "ITEMS SOLD 12")
    assert count.role != "item"


import pytest

from receipt_reader.parser import printed_item_count


@pytest.mark.parametrize(
    "footer",
    [
        "12/06/2026 15:14 123 2 278 110",
        "12062026 15:14 123 2 278 110",
        "I2/O6/2026 15:14 123 2 278 110",
        "12/06/26 15:14 123 2 278 110",
    ],
)
def test_footer_date_is_read_even_when_the_highlight_garbles_it(footer: str) -> None:
    lines = _tilted_photo()
    lines.insert(-1, OcrLine(footer, 0.96))
    assert parse_receipt(lines).receipt.transaction_date == "2026-12-06"


@pytest.mark.parametrize(
    "text",
    ["ITEMS SOLD - 12", "TOTAL NUMBER R OF ITEMS SOLD 厦 12", "TOTAL NUMBER OF ITEMS SOLD = 12"],
)
def test_printed_item_count_reads_costco_footer_variants(text: str) -> None:
    assert printed_item_count(text) == 12
