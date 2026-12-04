"""Voided entries are left out of the items (RL-100).

Registers print a cancelled sale line in different ways. These layouts are
synthetic; the parser must not depend on one store's exact wording.
"""

from __future__ import annotations

import pytest

from receipt_reader.local_ocr import OcrLine
from receipt_reader.parser import parse_receipt


def _parse(lines: list[str]):
    return parse_receipt([OcrLine(text, 0.99) for text in lines])


def _names(result) -> list[str]:
    return [item.name for item in result.receipt.items]


def _roles(result) -> dict[str, str]:
    return {decision.text: decision.role for decision in result.decisions}


def test_walmart_voided_entry_after_item_with_unpriced_repeat() -> None:
    result = _parse([
        "Walmart",
        "GV MILK 007874237419 F 3.06 N",
        "MS ASSTDANIS 194346713560 F 5.97 N",
        "** VOIDED ENTRY **",
        "MS ASSTDANIS 194346713560 F",
        "FRSKSHRED 48 012345678901 35.16 X",
        "SUBTOTAL 38.22",
        "TOTAL 38.22",
        "# ITEMS SOLD 2",
    ])

    assert _names(result) == ["GV MILK", "FRSKSHRED 48"]
    assert result.receipt.items[1].tax_marker == "X"
    assert not result.missing_item_candidates
    roles = _roles(result)
    assert roles["** VOIDED ENTRY **"] == "void"
    assert roles["MS ASSTDANIS 194346713560 F"] == "void"
    assert roles["MS ASSTDANIS 194346713560 F 5.97 N"] == "void"
    notes = " ".join(result.receipt.notes)
    assert "does not match" not in notes
    assert "Check for missing" not in notes
    assert "Voided entries" in notes


def test_void_pairs_by_upc_not_just_the_line_above() -> None:
    result = _parse([
        "Walmart",
        "MS ASSTDANIS 194346713560 F 5.97 N",
        "GV MILK 007874237419 F 3.06 N",
        "BANANAS 000000004011 F 1.20 N",
        "** VOIDED ENTRY **",
        "MS ASSTDANIS 194346713560 F",
        "SUBTOTAL 4.26",
        "TOTAL 4.26",
    ])

    assert _names(result) == ["GV MILK", "BANANAS"]


def test_upc_with_one_misread_digit_still_pairs() -> None:
    result = _parse([
        "Walmart",
        "MS ASSTDANIS 194346713560 F 5.97 N",
        "GV MILK 007874237419 F 3.06 N",
        "** VOIDED ENTRY **",
        "MS ASSTDANIS 194346718560 F",
        "SUBTOTAL 3.06",
        "TOTAL 3.06",
    ])

    assert _names(result) == ["GV MILK"]


@pytest.mark.parametrize(
    "marker",
    ["** V0IDED ENTRY **", "*** VOID ***", "ITEM VOID", "VOID ITEM", "VOIDED", "-- CANCELLED --"],
)
def test_marker_text_variants(marker: str) -> None:
    result = _parse([
        "Corner Market",
        "MILK 3.06",
        "DANISH 5.97",
        marker,
        "DANISH",
        "SUBTOTAL 3.06",
        "TOTAL 3.06",
    ])

    assert _names(result) == ["MILK"]


@pytest.mark.parametrize("repeat", ["DANISH -5.97", "DANISH 5.97-", "DANISH (5.97)"])
def test_marker_before_negative_repeat(repeat: str) -> None:
    result = _parse([
        "Corner Market",
        "MILK 3.06",
        "DANISH 5.97",
        "VOID ITEM",
        repeat,
        "EGGS 2.50",
        "SUBTOTAL 5.56",
        "TOTAL 5.56",
    ])

    assert _names(result) == ["MILK", "EGGS"]
    assert sum(item.line_total for item in result.receipt.items) == pytest.approx(5.56)


@pytest.mark.parametrize(
    "void_row", ["VOID DANISH 5.97-", "VOID DANISH -5.97", "** VOID ** DANISH 5.97", "DANISH 5.97 VOID"]
)
def test_marker_on_the_same_line_reverses_the_earlier_item(void_row: str) -> None:
    result = _parse([
        "Corner Market",
        "DANISH 5.97",
        "MILK 3.06",
        void_row,
        "SUBTOTAL 3.06",
        "TOTAL 3.06",
    ])

    assert _names(result) == ["MILK"]


def test_single_row_marked_void_is_not_counted() -> None:
    result = _parse([
        "Corner Market",
        "MILK 3.06",
        "DANISH 5.97 VOID",
        "SUBTOTAL 3.06",
        "TOTAL 3.06",
    ])

    assert _names(result) == ["MILK"]


def test_bare_marker_drops_neighbour_only_when_subtotal_confirms() -> None:
    confirmed = _parse([
        "Corner Market",
        "MILK 3.06",
        "DANISH 5.97",
        "** VOID **",
        "EGGS 2.50",
        "SUBTOTAL 5.56",
        "TOTAL 5.56",
    ])
    assert _names(confirmed) == ["MILK", "EGGS"]

    # "Before" placement: the marker precedes the voided item.
    before = _parse([
        "Corner Market",
        "MILK 3.06",
        "** VOID **",
        "DANISH 5.97",
        "EGGS 2.50",
        "SUBTOTAL 5.56",
        "TOTAL 5.56",
    ])
    assert _names(before) == ["MILK", "EGGS"]

    # The subtotal already includes every item: the void cancelled something
    # that was never charged, so nothing is removed.
    already_matches = _parse([
        "Corner Market",
        "MILK 3.06",
        "DANISH 5.97",
        "** VOID **",
        "EGGS 2.50",
        "SUBTOTAL 11.53",
        "TOTAL 11.53",
    ])
    assert _names(already_matches) == ["MILK", "DANISH", "EGGS"]
    assert "nothing was removed" in " ".join(already_matches.receipt.notes)

    unconfirmed = _parse([
        "Corner Market",
        "MILK 3.06",
        "DANISH 5.97",
        "** VOID **",
        "EGGS 2.50",
        "SUBTOTAL 20.00",
        "TOTAL 20.00",
    ])
    assert _names(unconfirmed) == ["MILK", "DANISH", "EGGS"]
    notes = " ".join(unconfirmed.receipt.notes)
    assert "could not be matched" in notes
    assert "does not match the printed subtotal" in notes


def test_voided_repeat_scan_keeps_the_charged_item() -> None:
    """Walmart 11/13 (RL-100): the second scan was voided, the first charged."""

    result = _parse([
        "Walmart",
        "GV MILK 007874237419 F 3.06 N",
        "MS ASSTDANIS 194346713560 F 5.97 N",
        "** VOIDED ENTRY **",
        "MS ASSTDANIS 194346713560 F",
        "SUBTOTAL 9.03",
        "TOTAL 9.03",
        "# ITEMS SOLD 2",
    ])

    assert _names(result) == ["GV MILK", "MS ASSTDANIS"]
    roles = _roles(result)
    assert roles["** VOIDED ENTRY **"] == "void"
    assert roles["MS ASSTDANIS 194346713560 F"] == "void"
    assert "still includes it" in " ".join(result.receipt.notes)


def test_unpriced_repeat_without_subtotal_or_count_is_kept_with_a_note() -> None:
    result = _parse([
        "Corner Market",
        "MILK 3.06",
        "DANISH 5.97",
        "** VOIDED ENTRY **",
        "DANISH",
    ])

    assert _names(result) == ["MILK", "DANISH"]
    assert "could not be matched" in " ".join(result.receipt.notes)


def test_negative_reversal_without_subtotal_cancels_the_sale() -> None:
    result = _parse([
        "Corner Market",
        "MILK 3.06",
        "DANISH 5.97",
        "VOID ITEM",
        "DANISH -5.97",
    ])

    assert _names(result) == ["MILK"]


def test_product_names_with_void_like_words_are_kept() -> None:
    result = _parse([
        "Corner Market",
        "VOID FILL FOAM 4.99",
        "AVOIDANCE TAPE 2.00",
        "CANCELLED CHECK FOLDER 1.50",
        "SUBTOTAL 8.49",
        "TOTAL 8.49",
    ])

    assert _names(result) == ["VOID FILL FOAM", "AVOIDANCE TAPE", "CANCELLED CHECK FOLDER"]


def test_receipt_without_voids_is_unchanged() -> None:
    result = _parse([
        "Corner Market",
        "DANISH 5.97",
        "DANISH 5.97",
        "SUBTOTAL 11.94",
        "TOTAL 11.94",
    ])

    assert _names(result) == ["DANISH", "DANISH"]
    assert "void" not in " ".join(result.receipt.notes).lower()
