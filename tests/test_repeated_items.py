"""Identical items on back-to-back rows whose prices OCR merged (RL-128).

Synthetic layouts based on the Walmart 12/14 receipt (RL-000120); the rule
must not depend on one store's wording.
"""

from __future__ import annotations

from receipt_reader.local_ocr import OcrLine
from receipt_reader.parser import parse_receipt


def _parse(lines: list[str]):
    return parse_receipt([OcrLine(text, 0.99) for text in lines])


def _items(result) -> list[tuple[str, float]]:
    return [(item.name, item.line_total) for item in result.receipt.items]


WALMART_1214 = [
    "Walmart",
    "ST# 09999 OP# 000000 TE# 00 TR# 00000",
    "# ITEMS SOLD 5",
    "TMPT PP 12CT 023100146790 96 XX",
    "TMPT PP 12CT 023100146790",
    "GV ANGL HAIR 078742085770 F 1.36 N",
    "GV ANGL HAIR 078742085770 F 1.36 N",
    "MARUCHAN 12P 041789002310 F 3.58 N",
    "SUBTOTAL 26.22",
    "TAX1 8.2500 % 1.64",
    "TOTAL 27.86",
]


def test_walmart_merged_prices_of_two_identical_rows() -> None:
    result = _parse(WALMART_1214)

    assert _items(result) == [
        ("TMPT PP 12CT", 9.96),
        ("TMPT PP 12CT", 9.96),
        ("GV ANGL HAIR", 1.36),
        ("GV ANGL HAIR", 1.36),
        ("MARUCHAN 12P", 3.58),
    ]
    assert result.receipt.subtotal == 26.22
    assert any("identical rows" in note for note in result.receipt.notes)


def test_repair_is_skipped_when_printed_count_disagrees() -> None:
    lines = [line if line != "# ITEMS SOLD 5" else "# ITEMS SOLD 6" for line in WALMART_1214]

    assert len(_parse(lines).receipt.items) == 3


def test_repair_is_skipped_when_fragment_does_not_end_the_price() -> None:
    lines = [
        line if not line.endswith("96 XX") else "TMPT PP 12CT 023100146790 95 XX"
        for line in WALMART_1214
    ]

    assert len(_parse(lines).receipt.items) == 3


def test_three_identical_rows_at_another_store() -> None:
    result = _parse([
        "CORNER GROCERY",
        "BANANA BUNCH 1. TT",
        "BANANA BUNCH",
        "BANANA BUNCH",
        "MILK GALLON 3.49",
        "SUBTOTAL 7.12",
        "TOTAL 7.12",
    ])

    assert _items(result) == [
        ("BANANA BUNCH", 1.21),
        ("BANANA BUNCH", 1.21),
        ("BANANA BUNCH", 1.21),
        ("MILK GALLON", 3.49),
    ]


def test_uneven_shortfall_is_not_split() -> None:
    result = _parse([
        "CORNER GROCERY",
        "BANANA BUNCH 21 TT",
        "BANANA BUNCH",
        "MILK GALLON 3.49",
        "SUBTOTAL 5.92",
        "TOTAL 5.92",
    ])

    assert _items(result) == [("MILK GALLON", 3.49)]
