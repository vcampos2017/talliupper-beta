"""Pay-at-the-pump fuel receipts (RL-121)."""

from __future__ import annotations

import pytest

from receipt_reader.local_ocr import OcrLine
from receipt_reader.parser import parse_receipt


def _parse(texts: list[str]):
    lines = [OcrLine(text, 0.99, (0, index * 40, 400, index * 40 + 30)) for index, text in enumerate(texts)]
    return parse_receipt(lines)


HEADER = ["GAS STATION #123", "Date: 12/09/26", "Time: 07:55AM", "CREDIT CARD"]


def test_column_layout_reads_fuel_item_and_zero_tax():
    result = _parse(
        HEADER
        + ["Pump Gallons Price", "2 11.655 $ 2.919", "Product: UNLEADED", "-----", "Total: $34.02"]
    )
    receipt = result.receipt
    assert len(receipt.items) == 1
    item = receipt.items[0]
    assert item.name == "Unleaded"
    assert item.category == "Fuel"
    assert item.quantity == pytest.approx(11.655)
    assert item.unit_price == pytest.approx(2.919)
    assert item.line_total == pytest.approx(34.02)
    assert receipt.subtotal == pytest.approx(34.02)
    assert receipt.tax == pytest.approx(0.0)
    assert receipt.total == pytest.approx(34.02)
    roles = {decision.text: decision.role for decision in result.decisions}
    assert roles["2 11.655 $ 2.919"] == "item"
    assert roles["Pump Gallons Price"] == "item_description"
    assert roles["Product: UNLEADED"] == "item_description"


def test_inline_gallons_at_price_layout():
    receipt = _parse(
        HEADER + ["PUMP# 04", "REGULAR", "10.250 G @ $3.099/G", "FUEL TOTAL $31.76", "TOTAL $31.76"]
    ).receipt
    assert [(item.name, item.quantity, item.line_total) for item in receipt.items] == [
        ("Regular", 10.25, 31.76)
    ]


def test_labeled_gallons_and_price_lines():
    receipt = _parse(
        HEADER + ["Pump: 7", "Grade: Diesel", "Gallons: 20.000", "Price/Gal: $3.459", "Total: $69.18"]
    ).receipt
    assert len(receipt.items) == 1
    assert receipt.items[0].name == "Diesel"
    assert receipt.items[0].line_total == pytest.approx(69.18)


def test_no_product_name_falls_back_to_fuel():
    receipt = _parse(HEADER + ["Gallons Price", "8.000 3.000", "Total: $24.00"]).receipt
    assert [(item.name, item.line_total) for item in receipt.items] == [("Fuel", 24.0)]


def test_in_store_fuel_row_with_price_is_not_added_twice():
    receipt = _parse(
        HEADER
        + ["UNLEADED 11.655G @ 2.919 34.02", "COFFEE 1.99", "SUBTOTAL 36.01", "TAX 0.16", "TOTAL 36.17"]
    ).receipt
    assert sum(1 for item in receipt.items if item.line_total == pytest.approx(34.02)) == 1


def test_three_decimal_numbers_without_gallons_context_are_not_fuel():
    receipt = _parse(HEADER + ["WEIGHT 1.420 2.990", "BANANAS 1.42", "Total: $1.42"]).receipt
    assert all(item.category != "Fuel" for item in receipt.items)


@pytest.mark.parametrize("header", ["QUIKTRIP #01234", "QUIKTAIP #01234", "QuikTrip"])
def test_quiktrip_store_name(header: str):
    receipt = _parse([header, "Date: 12/09/26", "Total: $34.02"]).receipt
    assert receipt.store_name == "QuikTrip"
