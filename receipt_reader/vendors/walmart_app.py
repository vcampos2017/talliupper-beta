"""Walmart app order page, read from phone screenshots (RL-123).

The Walmart app shows a past order as a scrolling page. People capture it as
several screenshots and read them as one receipt. Each product is a block::

    [photo]  Great Value Pork Egg Rolls, 10.8 oz,        $5.96
             4 Count                                    $2.98 ea
             27.6¢/oz
             Multipack Quantity: 1
             Qty 2
    Review item                                          + Add

and the page ends with an order summary::

    Payment method   Ending in 1234                   $286.94
    Items (38)                                        $282.91
    Savings                                            -$1.70
    Subtotal                                          $281.21
    Taxes                                               $5.73
    Total                                             $286.94

The general parser read this page line by line, so the payment amount and the
"Items (N)" amount became items, "$2.98 ea" unit prices became extra rows,
weight ranges such as "0.6 - 1.62 lb" became -$1.62, and both the original
and the sale price of a discounted product were kept. Text printed on the
product photo was also glued to names, and every screenshot repeats the phone
status bar and the page header (whose amount is the cart badge, not the
order).

This profile turns each product block into one row the general parser
already understands (``NAME 2@2.98 5.96``), keeps only the summary lines
(Subtotal, Tax, Total, item count), and drops screen chrome. The price on
the right of a product is the amount charged for the whole row, after
savings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from statistics import median

from ..local_ocr import OcrLine
from . import VendorProfile

# "Dec 08, 2026 order" page title, often followed by the cart badge amount.
_ORDER_HEADER = re.compile(
    r"^\s*(?P<date>(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)[A-Z]*\.?"
    r"\s+\d{1,2},?\s+20\d{2})\s+order\b(?P<rest>.*)$",
    re.IGNORECASE,
)
_CART_BADGE = re.compile(r"^\s*\$\s?\d{1,5}\.\d{2}\s*$")
# Phone status bar: "11:29 J 14", "11:30 ll 川 12", "11:52 川 194".
_STATUS_BAR = re.compile(r"^\s*\d{1,2}:\d{2}(?!\d)(?!.*\$)")
_REVIEW_ITEM = re.compile(r"\bREVIEW\s+ITEM\b|^\s*\+?\s*ADD\s*$", re.IGNORECASE)
_ITEMS_DELIVERED = re.compile(
    r"^\s*\d+\s+items?\s+(?:delivered|shopped|in\s+this\s+order)\b", re.IGNORECASE
)
# The page after the products: survey, help menu, ads and the order summary.
_TRAILER_START = re.compile(
    r"\bHOW\s+WAS\s+YOUR\b|\bHOW\s+CAN\s+WE\s+HELP\b|\bPAYMENT\s+METHOD\b|"
    r"\bWRAP\s+UP\s+THE\b|^\s*SPONSORED\b|^\s*ITEMS\s*\(\s*\d+\s*\)",
    re.IGNORECASE,
)
_SIGNALS = (
    re.compile(r"\bREVIEW\s+ITEM\b", re.IGNORECASE),
    re.compile(r"\bINHOME\s+DELIVERY\b", re.IGNORECASE),
    re.compile(r"\bORDERED\s+PRICE\b", re.IGNORECASE),
    _ITEMS_DELIVERED,
    re.compile(r"\bMULTIPACK\s+QUANTITY\b", re.IGNORECASE),
)

_MONEY = r"\d{1,5}(?:,\d{3})*\.\d{2}"
_ORDERED_PRICE = re.compile(rf"\bORDERED\s+PRICE\b\s*\$?\s?(?:{_MONEY})?", re.IGNORECASE)
_FROM_SAVINGS = re.compile(rf"-?\$\s?{_MONEY}\s+FROM\s+SAVINGS\b", re.IGNORECASE)
_QTY = re.compile(r"\bQTY\s*:?\s*(?P<qty>\d{1,3})\b", re.IGNORECASE)
_UNIT_EACH = re.compile(rf"\$\s?(?P<unit>{_MONEY})\s*/?\s*EA\b\.?", re.IGNORECASE)
_UNIT_WEIGHT = re.compile(
    rf"\$\s?{_MONEY}\s*/\s*(?:LBS?|OZ|KG|G|FL\s*OZ|CT|COUNT)\b", re.IGNORECASE
)
_CENTS_RATE = re.compile(r"\d+(?:\.\d+)?\s*¢\s*/\s*[A-Z ]{1,6}\b\.?", re.IGNORECASE)
_ATTRIBUTE = re.compile(
    r"\b(?:MULTIPACK\s+QUANTITY|COUNT\s+PER\s+PACK|FLAVOR|PRODUCT\s+LINE|SIZE|"
    r"COLOR|SCENT|STYLE)\s*:.*$",
    re.IGNORECASE,
)
# The charged price at the end of a name line; "14$4.71" (a size glued to the
# price) still ends in a price.
_PRICE_AT_END = re.compile(rf"(?:^|(?<=\S)|\s)\$\s?(?P<amount>{_MONEY})\s*$")
_SUMMARY_AMOUNT = re.compile(rf"(?P<sign>-)?\$\s?(?P<amount>{_MONEY})\s*$")
_SUBTOTAL = re.compile(r"\bSUB\s*-?\s*TOTAL\b", re.IGNORECASE)
_TAXES = re.compile(r"\b(?:SALES\s+)?TAX(?:ES)?\b", re.IGNORECASE)
_TOTAL = re.compile(r"^\W*TOTAL\b", re.IGNORECASE)
_ITEM_COUNT = re.compile(r"\bITEMS\s*\(\s*(?P<count>\d{1,3})\s*\)", re.IGNORECASE)
_FEE = re.compile(r"\b(?:DELIVERY|SERVICE\s+FEE|BAG\s+FEE|DRIVER\s+TIP|TIP)\b", re.IGNORECASE)

# Text printed on the product photo sits left of the product-name column.
# A line that starts this far left of the column is photo text, not name text.
_PHOTO_COLUMN_RATIO = 0.88


def detect(lines: list[OcrLine]) -> bool:
    """Recognize the Walmart app order page from its title and page labels."""

    if not any(_ORDER_HEADER.match(line.text) for line in lines):
        return False
    signals = sum(
        1 for pattern in _SIGNALS if any(pattern.search(line.text) for line in lines)
    )
    return signals >= 1


@dataclass
class _Block:
    lines: list[OcrLine] = field(default_factory=list)
    after_page_break: bool = False


def _name_column_left(lines: list[OcrLine]) -> float | None:
    """Left edge of the product-name column, from priced name lines."""

    edges = [
        line.box[0]
        for line in lines
        if line.box is not None
        and _PRICE_AT_END.search(line.text)
        and not _UNIT_EACH.search(line.text)
        and not _ORDER_HEADER.match(line.text)
        and not _ORDERED_PRICE.search(line.text)
        and not _FROM_SAVINGS.search(line.text)
        and not _TRAILER_START.search(line.text)
    ]
    return median(edges) if edges else None


def _is_photo_text(line: OcrLine, column_left: float | None) -> bool:
    return (
        column_left is not None
        and line.box is not None
        and line.box[0] < column_left * _PHOTO_COLUMN_RATIO
    )


def _union_box(lines: list[OcrLine]):
    boxes = [line.box for line in lines if line.box is not None]
    if not boxes:
        return None
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


@dataclass
class _Product:
    name: str
    prices: list[float]
    quantity: int | None
    unit_price: float | None
    lines: list[OcrLine]


def _read_block(block: _Block, column_left: float | None) -> _Product:
    name_parts: list[str] = []
    prices: list[float] = []
    quantity: int | None = None
    unit_price: float | None = None
    used: list[OcrLine] = []
    for line in block.lines:
        text = line.text
        photo_text = _is_photo_text(line, column_left)
        text = _ORDERED_PRICE.sub(" ", text)
        text = _FROM_SAVINGS.sub(" ", text)
        if (qty := _QTY.search(text)) is not None:
            quantity = int(qty.group("qty"))
            text = _QTY.sub(" ", text)
        if (each := _UNIT_EACH.search(text)) is not None:
            unit_price = float(each.group("unit").replace(",", ""))
            text = _UNIT_EACH.sub(" ", text)
        text = _UNIT_WEIGHT.sub(" ", text)
        text = _CENTS_RATE.sub(" ", text)
        text = _ATTRIBUTE.sub(" ", text)
        if (price := _PRICE_AT_END.search(text)) is not None:
            prices.append(float(price.group("amount").replace(",", "")))
            text = text[: price.start()]
            used.append(line)
        if photo_text:
            continue
        text = " ".join(text.split()).strip(" ;|-")
        if sum(character.isalpha() for character in text) >= 2:
            name_parts.append(text)
            if line not in used:
                used.append(line)
    name = " ".join(name_parts)
    name = re.sub(r"\s+,", ",", name).strip(" ,")
    return _Product(name, prices, quantity, unit_price, used)


def _quantity_from_unit_price(unit_price: float | None, total: float) -> int | None:
    """Whole count implied by "$4.98 ea" and the row price, if it divides evenly."""

    if unit_price is None or unit_price <= 0:
        return None
    ratio = total / unit_price
    count = round(ratio)
    if count < 1 or abs(count * unit_price - total) > 0.02:
        return None
    return count


def _resolved_quantity(quantity: int | None, unit_price: float | None, total: float) -> int:
    """Pick the row quantity, using the printed unit price as a check.

    The "Qty N" line sits at the bottom of a product block, so it is the part
    most often cut off between screenshots or misread by OCR. The "$X.XX ea"
    line is printed next to the price whenever more than one was bought, so
    ``total / each`` is a reliable second source. When the two disagree the
    arithmetic wins: the charged price and the unit price are both money
    figures the receipt states, while a lone digit after "Qty" is easy to
    misread. (12/08 order: soymilk $9.96 at $4.98 ea was saved as Qty 1
    because its Qty row fell between two screenshots.)
    """

    implied = _quantity_from_unit_price(unit_price, total)
    if implied is not None and implied != quantity:
        return implied
    return quantity or 1


def _product_row(product: _Product) -> OcrLine:
    # A product shown with its original and sale price ("$13.70", "$12.00",
    # "$1.70 from savings") is charged the lower one.
    total = min(product.prices)
    quantity = _resolved_quantity(product.quantity, product.unit_price, total)
    text = product.name
    if quantity > 1:
        unit = product.unit_price
        if unit is None or abs(unit * quantity - total) > 0.02:
            unit = round(total / quantity, 2)
        text = f"{text} {quantity}@{unit:.2f}"
    confidence = min(line.confidence for line in product.lines)
    return OcrLine(f"{text} {total:.2f}", confidence, _union_box(product.lines))


def _summary_row(line: OcrLine) -> OcrLine | None:
    text = line.text
    amount = _SUMMARY_AMOUNT.search(text)
    if (count := _ITEM_COUNT.search(text)) is not None:
        return OcrLine(f"{count.group('count')} Items", line.confidence, line.box)
    if amount is None:
        return None
    value = amount.group("amount").replace(",", "")
    if _SUBTOTAL.search(text):
        return OcrLine(f"Subtotal {value}", line.confidence, line.box)
    if _TAXES.search(text):
        return OcrLine(f"Tax {value}", line.confidence, line.box)
    if _TOTAL.search(text):
        return OcrLine(f"Total {value}", line.confidence, line.box)
    if _FEE.search(text) and float(value) > 0:
        # Kept after the subtotal so it is never read as a product.
        return OcrLine(text, line.confidence, line.box)
    # Payment ("Ending in ... $286.94"), savings and other amounts are not
    # products, and the product prices are already net of savings.
    return None


def preprocess(lines: list[OcrLine]) -> list[OcrLine]:
    column_left = _name_column_left(lines)
    header: OcrLine | None = None
    blocks: list[_Block] = [_Block()]
    trailer: list[OcrLine] = []
    in_trailer = False
    previous_was_header = False

    for line in lines:
        text = line.text
        if in_trailer and _ORDER_HEADER.match(text):
            # Another screenshot follows the summary: the images were not in
            # top-to-bottom order. Keep reading its products (RL-124).
            in_trailer = False
        if in_trailer or _TRAILER_START.search(text):
            in_trailer = True
            trailer.append(line)
            continue
        header_match = _ORDER_HEADER.match(text)
        if header_match is not None:
            if header is None:
                header = OcrLine(
                    f"{header_match.group('date')} order", line.confidence, line.box
                )
            # A new screenshot begins. If the current block already has its
            # price, the next product may start without a "Review item" row
            # between them (the bottom of the last product was cut off).
            if blocks[-1].lines and _read_block(blocks[-1], column_left).prices:
                blocks.append(_Block(after_page_break=True))
            previous_was_header = True
            continue
        if previous_was_header and _CART_BADGE.match(text):
            previous_was_header = False
            continue
        previous_was_header = False
        if _STATUS_BAR.match(text) or _ITEMS_DELIVERED.match(text):
            continue
        if _REVIEW_ITEM.search(text):
            if blocks[-1].lines:
                blocks.append(_Block())
            continue
        blocks[-1].lines.append(line)

    products: list[_Product] = []
    for block in blocks:
        if not block.lines:
            continue
        product = _read_block(block, column_left)
        if not product.prices:
            if products and block.after_page_break:
                # The rest of the previous product continued on the next
                # screenshot (its quantity or unit price).
                previous = products[-1]
                if previous.quantity is None:
                    previous.quantity = product.quantity
                if previous.unit_price is None:
                    previous.unit_price = product.unit_price
            # Any other unpriced block (an ad, a banner) is not a product.
            continue
        if not product.name:
            product.name = "Walmart item"
        products.append(product)

    result: list[OcrLine] = []
    if header is not None:
        result.append(header)
    result.extend(_product_row(product) for product in products)
    for line in trailer:
        summary = _summary_row(line)
        if summary is not None:
            result.append(summary)
    return result


def metadata_reason(text: str) -> str | None:
    return None


PROFILE = VendorProfile(
    name="Walmart",
    detect=detect,
    preprocess=preprocess,
    metadata_reason=metadata_reason,
    trusted_item_rows=True,
)
