"""Costco warehouse receipt layout.

A Costco receipt prints each purchase as ``[E] ITEM# NAME PRICE [A]``. A
member coupon is its own row right under the product it applies to, naming
that product's item number after a slash::

    E  1849333 TC MUFFIN                 6.99
       1935088 PET THROW                19.99 A
    0000398906 /1935088                  5.00-A
     4 @ 9.99
       2104190 27G BIN/LID              39.96 A
                SUBTOTAL               139.88

and the footer counts units: ``TOTAL NUMBER OF ITEMS SOLD = 12``.

The general parser skipped the coupon rows (so the items added up to $25
more than the subtotal), dropped the ``4 @ 9.99`` quantity printed above the
bins, and kept the leading ``E`` and item numbers in the names. This profile
rewrites each product as one row the parser already understands
(``27G BIN/LID 4@9.99 39.96 T``), follows it with ``COUPON 5.00`` when a
coupon names it, and tidies the footer count.

Markers: ``A`` after a price is Costco's taxed flag (the footer prints
``A 8.25% TAX``), recorded as ``T``. The ``E`` before an item number is not
about tax, and on a skewed photo OCR attaches it to the neighboring row, so
it is dropped. Rows without ``A`` keep an unknown marker.

The date is printed inside a black highlight that OCR often cannot read. The
receipt barcode ends with the same date and time (``...261206 1514`` for
12/06/2026 15:14), so when no date line was read, one is added from it.
"""

from __future__ import annotations

import re

from ..local_ocr import OcrLine
from . import VendorProfile

_NAME = re.compile(r"C\s*O\s*S\s*T\s*C\s*O|^\W*OSTCO\b|\bWHOLESALE\b", re.IGNORECASE)
# "TOTAL NUMBER OF ITEMS SOLD = 12"; OCR may keep only "ITEMS SOLD - 12" or
# put a stray glyph before the count.
_ITEMS_SOLD = re.compile(r"\bITEMS\s+SOLD\b\D*(?P<count>\d{1,3})\s*$", re.IGNORECASE)
_INSTANT_SAVINGS = re.compile(r"\bINSTANT\s+SAVINGS\b", re.IGNORECASE)

_MONEY = r"\d{1,5}\.\d{2}"
# "E 1935088 PET THROW 19.99 A", "1935088PET THROW 19.99A"
_ITEM = re.compile(
    rf"^\s*(?:E\s+)?(?P<code>\d{{5,8}})(?:\s+|(?=[A-Za-z]))(?P<name>\S.*?)\s+"
    rf"(?P<price>{_MONEY})\s*(?P<tax>A)?\s*$"
)
# "0000398906 /1935088 5.00-A": coupon number, the product's item number,
# then the amount with a trailing minus. OCR may garble the middle
# ("/ 5//1935088", "/1|935088", or the slash read as 1: "11935088"), so a
# coupon row is any digits-and-slashes row ending in "AMOUNT-" or "AMOUNT-A".
_COUPON = re.compile(
    rf"^\s*\d{{6,}}[\d\s/|]*?\s(?P<amount>{_MONEY})\s*-\s*A?\s*$"
)
_COUPON_CODE = re.compile(r"/+\s*(?P<code>\d[\d|]{4,8})")
# A Costco product row: an optional E, then a 7-digit item number.
_ITEM_SHAPE = re.compile(r"^\s*(?:E\s+)?\d{7}\s*[A-Za-z0-9]")
_QUANTITY = re.compile(rf"^\s*(?P<qty>\d{{1,3}})\s*@\s*(?P<unit>{_MONEY})\s*$")
_SUBTOTAL = re.compile(r"\bSUB\s*-?\s*TOTAL\b", re.IGNORECASE)
# The footer repeats the tax ("A 8.25% TAX 9.48", "TOTAL TAX 9.48"). The
# general parser adds every tax line, so the repeats would triple it.
_FOOTER_TAX = re.compile(r"^\s*(?:[A-Z]\s+\d{1,2}(?:\.\d+)?\s*%\s*TAX|TOTAL\s+TAX)\b", re.IGNORECASE)
# Costco register barcode: ...YYMMDDHHMM at the end, 20-26 digits in all.
_BARCODE = re.compile(r"^\s*\d{10,16}(?P<yy>\d{2})(?P<mm>\d{2})(?P<dd>\d{2})(?P<hh>\d{2})(?P<mi>\d{2})\s*$")
# Footer: "12/06/2026 15:14 123 2 278 110" (date, time, warehouse, register,
# transaction, operator). The date is printed inside a black highlight, so
# OCR may lose its slashes ("12062026") or read 1 as I/l/| and 0 as O.
_FOOTER_DATE = re.compile(
    r"^\s*(?P<date>[0-9IlO|/.\-\s]{6,14}?)\s*(?P<time>\d{1,2}:\d{2})\s+\d{2,4}\s+\d{1,3}\s+\d{1,5}\b"
)
_DATE = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")


def detect(lines: list[OcrLine]) -> bool:
    """Costco by name near the top, or by its footer and coupon layout."""

    if any(_NAME.search(line.text) for line in lines[:6]):
        return True
    # The logo is a graphic OCR often skips. Costco's coupon rows and 7-digit
    # item rows are distinctive enough on their own.
    coupons = sum(1 for line in lines if _COUPON.match(line.text))
    items = sum(1 for line in lines if _ITEM_SHAPE.match(line.text))
    has_footer = any(_ITEMS_SOLD.search(line.text) for line in lines) and any(
        _INSTANT_SAVINGS.search(line.text) for line in lines
    )
    return (coupons >= 1 and has_footer) or (coupons >= 2 and items >= 2)


def _footer_date(line: OcrLine) -> OcrLine | None:
    match = _FOOTER_DATE.match(line.text)
    if match is None:
        return None
    digits = re.sub(r"\D", "", match["date"].translate(str.maketrans("Il|O", "1110")))
    if len(digits) == 8:
        month, day, year = int(digits[:2]), int(digits[2:4]), int(digits[4:])
    elif len(digits) == 6:
        month, day, year = int(digits[:2]), int(digits[2:4]), 2000 + int(digits[4:])
    else:
        return None
    if not (1 <= month <= 12 and 1 <= day <= 31 and 2000 <= year <= 2099):
        return None
    return OcrLine(f"{month:02d}/{day:02d}/{year} {match['time']}", line.confidence, line.box)


def _barcode_date(lines: list[OcrLine]) -> OcrLine | None:
    for line in reversed(lines):
        match = _BARCODE.match(line.text)
        if match is None:
            continue
        month, day = int(match["mm"]), int(match["dd"])
        hour, minute = int(match["hh"]), int(match["mi"])
        if 1 <= month <= 12 and 1 <= day <= 31 and hour < 24 and minute < 60:
            return OcrLine(
                f"{month:02d}/{day:02d}/20{match['yy']} {hour:02d}:{minute:02d}",
                line.confidence,
                line.box,
            )
    return None


def preprocess(lines: list[OcrLine]) -> list[OcrLine]:
    result: list[OcrLine] = []
    pending_quantity: tuple[int, float] | None = None
    in_items = True
    for line in lines:
        text = line.text
        if _SUBTOTAL.search(text):
            in_items = False
        if (count := _ITEMS_SOLD.search(text)) is not None:
            result.append(OcrLine(f"ITEMS SOLD {count['count']}", line.confidence, line.box))
            continue
        if not in_items:
            if (footer_date := _footer_date(line)) is not None:
                result.append(footer_date)
                continue
            if not _FOOTER_TAX.match(text):
                result.append(line)
            continue
        if (quantity := _QUANTITY.match(text)) is not None:
            pending_quantity = (int(quantity["qty"]), float(quantity["unit"]))
            continue
        if (coupon := _COUPON.match(text)) is not None:
            # Printed right under the product it names; the general parser
            # applies a COUPON row to the item just before it.
            code = _COUPON_CODE.search(text)
            label = f"COUPON {code['code'].replace('|', '')}" if code else "COUPON"
            result.append(OcrLine(f"{label} {coupon['amount']}", line.confidence, line.box))
            continue
        if (item := _ITEM.match(text)) is not None:
            price = float(item["price"])
            name = " ".join(item["name"].split())
            row = name
            if pending_quantity is not None:
                qty, unit = pending_quantity
                if qty >= 2 and abs(qty * unit - price) <= 0.02:
                    row = f"{name} {qty}@{unit:.2f}"
            pending_quantity = None
            row = f"{row} {item['price']}"
            if item["tax"]:
                row += " T"
            result.append(OcrLine(row, line.confidence, line.box))
            continue
        result.append(line)

    if not any(_DATE.search(line.text) for line in result):
        date_line = _barcode_date(lines)
        if date_line is not None:
            result.append(date_line)
    return result


def metadata_reason(text: str) -> str | None:
    return None


PROFILE = VendorProfile(
    name="Costco",
    detect=detect,
    preprocess=preprocess,
    metadata_reason=metadata_reason,
)
