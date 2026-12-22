"""Walmart app order page read from phone screenshots (RL-123)."""

from __future__ import annotations

from receipt_reader.local_ocr import OcrLine
from receipt_reader.parser import parse_receipt
from receipt_reader.vendors import vendor_profile_for

NAME_X = 330  # left edge of the product-name column
PHOTO_X = 160  # text printed on a product photo, left of the names


def _lines(rows: list[tuple[str, int]]) -> list[OcrLine]:
    lines = []
    for y, (text, x) in enumerate(rows):
        lines.append(OcrLine(text, 0.98, (x, y * 50, x + 600, y * 50 + 40)))
    return lines


def _order_page() -> list[OcrLine]:
    """Two screenshots of a masked order page, with the noise seen on 12/08."""

    return _lines([
        # Screenshot 1
        ("11:29 J 14", 80),
        ("Dec 08, 2026 order $9.89", 350),
        ("4 items delivered", 40),
        ("Sirloin Steak, Choice Beef, $15.69", NAME_X),
        ("3-4 per Tray, Fresh, 0.6 - 1.62 lb", NAME_X),
        ("$14.94/lb", NAME_X),
        ("Qty 1", NAME_X),
        ("Ordered price $26.90", NAME_X),
        ("Review item +Add", 40),
        ("Boneless Chicken Breasts, $12.00", NAME_X),
        ("3.0 - 7.3 lb Tray $13.70", NAME_X),
        ("$2.23/lb", NAME_X),
        ("Chicken Breasts Qty 1", PHOTO_X),
        ("$1.70 from savings", NAME_X),
        ("Review item +Add", 40),
        ("Pork Egg Rolls, 10.8 oz, $5.96", NAME_X),
        ("a $2.98 ea", PHOTO_X - 20),
        ("Egg Rolls Pork", PHOTO_X),
        ("27.6¢/oz", NAME_X),
        ("Multipack Quantity: 1", NAME_X),
        # Bottom of this product (its Qty and Review item) is cut off.
        # Screenshot 2
        ("11:30 ll 12", 80),
        ("Dec 08, 2026 order", 350),
        ("$9.89", 950),
        ("Qty 2", NAME_X),
        ("Review item +Add", 40),
        ("Bakery Bread Loaf, White, 14$4.71", NAME_X),
        ("oz, 1 Loaf", NAME_X),
        ("Qty 3", NAME_X),
        ("Ordered price $4.71", NAME_X),
        ("Review item +Add", 40),
        ("AA Alkaline Battery, 8 Count $6.97", NAME_X),
        ("Qty 1", NAME_X),
        ("Review item +Add", 40),
        ("How was your InHome delivery experienc...", 40),
        ("Start a return for refund or replacement >", 40),
        ("Wrap up the good stuff Black Label", 40),
        ("Payment method", 40),
        ("Ending in [REDACTED PAYMENT NUMBER] $47.21", 40),
        ("Items (5) $47.03", 40),
        ("Savings -$1.70", 40),
        ("Subtotal $45.33", 40),
        ("InHome delivery $0.00", 40),
        ("Taxes $1.88", 40),
        ("Total $47.21", 40),
        ("Order# [REDACTED PAYMENT NUMBER]", 40),
    ])


def test_order_page_is_read_as_one_row_per_product() -> None:
    result = parse_receipt(_order_page())
    receipt = result.receipt

    assert receipt.store_name == "Walmart"
    assert receipt.transaction_date == "2026-12-08"
    assert [item.line_total for item in receipt.items] == [15.69, 12.00, 5.96, 4.71, 6.97]
    assert round(sum(item.line_total for item in receipt.items), 2) == receipt.subtotal == 45.33
    assert receipt.tax == 1.88
    assert receipt.total == 47.21


def test_payment_and_item_count_amounts_are_not_products() -> None:
    receipt = parse_receipt(_order_page()).receipt

    names = " ".join(item.name for item in receipt.items)
    assert "Ending in" not in names
    assert "Items (" not in names
    assert all(item.line_total > 0 for item in receipt.items)  # no "-1.62 lb"


def test_quantities_and_unit_prices_come_from_qty_and_each_rows() -> None:
    receipt = parse_receipt(_order_page()).receipt
    by_total = {item.line_total: item for item in receipt.items}

    egg_rolls = by_total[5.96]
    assert (egg_rolls.quantity, egg_rolls.unit_price) == (2, 2.98)  # Qty on next screenshot
    bread = by_total[4.71]
    assert bread.quantity == 3 and bread.unit_price == 1.57  # price glued to "14"
    assert by_total[15.69].quantity == 1


def test_sale_price_wins_over_original_price() -> None:
    receipt = parse_receipt(_order_page()).receipt

    chicken = receipt.items[1]
    assert chicken.line_total == 12.00
    assert 13.70 not in [item.line_total for item in receipt.items]


def test_photo_text_and_screen_chrome_stay_out_of_names() -> None:
    receipt = parse_receipt(_order_page()).receipt

    assert receipt.items[1].name == "Boneless Chicken Breasts, 3.0 - 7.3 lb Tray"
    assert receipt.items[2].name == "Pork Egg Rolls, 10.8 oz"
    assert receipt.items[3].name == "Bakery Bread Loaf, White, 14 oz, 1 Loaf"
    names = " ".join(item.name for item in receipt.items)
    for chrome in ("11:29", "Review item", "Ordered price", "Egg Rolls Pork", "¢", "Multipack"):
        assert chrome not in names


def test_product_words_that_look_like_payment_text_are_kept() -> None:
    receipt = parse_receipt(_order_page()).receipt

    assert receipt.items[4].name == "AA Alkaline Battery, 8 Count"


def test_printed_item_count_matches_rows() -> None:
    result = parse_receipt(_order_page())

    count_decision = next(d for d in result.decisions if d.text == "5 Items")
    assert count_decision.role != "item"
    assert len(result.receipt.items) == 5


def test_order_page_without_ocr_boxes_still_balances() -> None:
    lines = [OcrLine(line.text, line.confidence) for line in _order_page()]
    receipt = parse_receipt(lines).receipt

    assert round(sum(item.line_total for item in receipt.items), 2) == 45.33


def test_store_receipts_do_not_use_the_order_page_profile() -> None:
    paper = [OcrLine(text, 0.99) for text in [
        "WALMART",
        "GV HALF HALF 007874235187 F 2.54 N",
        "Ordered price 2.54",
        "SUBTOTAL 2.54",
        "TOTAL 2.54",
    ]]
    assert vendor_profile_for(paper) is None


def _soymilk_split_across_screenshots(qty_line: str | None) -> list[OcrLine]:
    """The 12/08 soymilk row: its Qty fell between two screenshots."""

    rows = [
        ("11:29 C 13", 80),
        ("Dec 08, 2026 order $9.89", 350),
        ("West Life Organic Soymilk 64 fl. oz. $9.96", NAME_X),
        ("LIFE $4.98 ea", PHOTO_X),
        ("7.8¢/floz", NAME_X),
        ("Multipack Quantity: 1", NAME_X),
    ]
    if qty_line is not None:
        rows.append((qty_line, NAME_X))
    rows += [
        # Screenshot 2 starts at the next product.
        ("11:29 C 13", 80),
        ("Dec 08, 2026 order", 350),
        ("$9.89", 950),
        ("Great Value Half & Half, 32 fl oz $2.54", NAME_X),
        ("Qty 1", NAME_X),
        ("Review item +Add", 40),
        ("Payment method", 40),
        ("Items (2) $12.50", 40),
        ("Subtotal $12.50", 40),
        ("Taxes $0.00", 40),
        ("Total $12.50", 40),
    ]
    return _lines(rows)


def test_missing_qty_is_recovered_from_each_price() -> None:
    receipt = parse_receipt(_soymilk_split_across_screenshots(None)).receipt
    soymilk = receipt.items[0]

    assert soymilk.line_total == 9.96
    assert (soymilk.quantity, soymilk.unit_price) == (2, 4.98)
    assert receipt.items[1].quantity == 1


def test_misread_qty_yields_to_each_price_arithmetic() -> None:
    receipt = parse_receipt(_soymilk_split_across_screenshots("Qty 1")).receipt

    assert (receipt.items[0].quantity, receipt.items[0].unit_price) == (2, 4.98)


def test_each_price_that_does_not_divide_keeps_printed_qty() -> None:
    lines = _soymilk_split_across_screenshots("Qty 3")
    lines[3] = OcrLine("LIFE $4.50 ea", 0.98, lines[3].box)  # 9.96 / 4.50 is not whole
    receipt = parse_receipt(lines).receipt

    assert receipt.items[0].quantity == 3
