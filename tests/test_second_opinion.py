"""RL-80: when to offer the local AI second opinion, and which lines it reads."""

from dataclasses import asdict

import pytest

from receipt_reader.parser import parse_receipt
from receipt_reader.receipt_library import discover_fixtures
from receipt_reader.second_opinion import (
    LOW_CONFIDENCE_CUTOFF,
    second_opinion_reasons,
    select_uncertain_lines,
)


def receipt(items=(), subtotal=None, confidence=0.97):
    return {
        "items": [
            {"name": name, "quantity": qty, "line_total": total}
            for name, qty, total in items
        ],
        "subtotal": subtotal,
        "confidence": confidence,
    }


def test_clean_receipt_gets_no_offer():
    clean = receipt([("BRASS KEY", 1, 3.00), ("ZINC TOKEN", 1, 0.10)], subtotal=3.10)
    assert second_opinion_reasons(clean, "BRASS KEY 3.00\nZINC TOKEN 0.10") == ()


def test_low_confidence_score_is_a_reason():
    shaky = receipt([("BRASS KEY", 1, 3.00)], subtotal=3.00, confidence=0.80)
    (reason,) = second_opinion_reasons(shaky, "BRASS KEY 3.00")
    assert "80%" in reason and f"{LOW_CONFIDENCE_CUTOFF:.0%}" in reason


def test_cutoff_is_strictly_below():
    at_cutoff = receipt([("BRASS KEY", 1, 3.00)], subtotal=3.00,
                        confidence=LOW_CONFIDENCE_CUTOFF)
    assert second_opinion_reasons(at_cutoff, "BRASS KEY 3.00") == ()


def test_items_not_adding_up_is_a_reason_even_with_high_confidence():
    short = receipt([("BRASS KEY", 1, 3.00)], subtotal=5.35)
    (reason,) = second_opinion_reasons(short, "BRASS KEY 3.00\nSUBTOTAL 5.35")
    assert "$3.00" in reason and "$5.35" in reason


def test_a_cent_of_rounding_is_not_a_mismatch():
    close = receipt([("BRASS KEY", 1, 3.00)], subtotal=3.01)
    assert second_opinion_reasons(close, "BRASS KEY 3.00") == ()


def test_charged_tip_outside_subtotal_is_not_a_mismatch():
    with_tip = receipt([("NOODLES", 1, 20.00), ("Tip", 1, 4.00)], subtotal=20.00)
    assert second_opinion_reasons(with_tip, "NOODLES 20.00\nTIP 4.00") == ()


def test_printed_item_count_mismatch_is_a_reason():
    two_rows = receipt([("BRASS KEY", 1, 3.00), ("ZINC TOKEN", 1, 0.10)], subtotal=3.10)
    reasons = second_opinion_reasons(two_rows, "BRASS KEY 3.00\nZINC TOKEN 0.10\n# ITEMS SOLD 3")
    assert reasons == ("The receipt says 3 items, but 2 item rows were found.",)


def test_printed_count_of_units_matches():
    units = receipt([("BRASS KEY", 3, 9.00)], subtotal=9.00)
    assert second_opinion_reasons(units, "3 BRASS KEY 9.00\n# ITEMS SOLD 3") == ()


def test_no_offer_without_ocr_text():
    shaky = receipt(confidence=0.10)
    assert second_opinion_reasons(shaky, "  ") == ()


# Regression library: the cutoff must flag receipts that need help and leave
# clean ones alone. Walmart's faded rows are the library's one item problem;
# the faded 2026-11-16 Petco reads correctly but its OCR confidence is low.
FADED_PETCO = "petco/2026-11-16-faded-glued-taxable-total"


def library_offers():
    offers = {}
    for fixture in discover_fixtures():
        parsed = parse_receipt(list(fixture.lines))
        text = "\n".join(line.text for line in fixture.lines)
        offers[fixture.name] = second_opinion_reasons(parsed.receipt.model_dump(), text)
    return offers


def test_library_offers_only_where_items_need_help():
    offers = library_offers()
    assert offers["walmart/2026-10-11-faded-rows"], "faded rows must get the prompt"
    flagged = {name for name, reasons in offers.items() if reasons}
    assert flagged == {"walmart/2026-10-11-faded-rows", FADED_PETCO}
    # Only the low reading confidence, not an item or count problem.
    assert offers[FADED_PETCO] == ("The reading confidence is 85%, below 88%.",)


# Line selection

def decision(index, text, role, confidence=0.95):
    return {"index": index, "text": text, "confidence": confidence,
            "role": role, "reason": ""}


OCR = "\n".join([
    "SYNTHETIC MARKET",      # 1
    "10/05/2026",            # 2
    "123 ANY STREET",        # 3
    "BRASS KEY",             # 4
    "3.00",                  # 5
    "QUARTZ PEBBLE",         # 6 not used by the parser
    "ZINC TOKEN 0.10",       # 7 used, but read poorly
    "CEDAR BLOCK 4.00",      # 8
    "SUBTOTAL 7.10",         # 9
    "TAX 0.00",              # 10
    "TOTAL 7.10",            # 11
    "THANK YOU",             # 12
])
DECISIONS = [
    decision(1, "SYNTHETIC MARKET", "store"),
    decision(2, "10/05/2026", "date"),
    decision(3, "123 ANY STREET", "ignored"),
    decision(4, "BRASS KEY 3.00", "item"),   # parser joined lines 4 and 5
    decision(5, "QUARTZ PEBBLE", "ignored"),
    decision(6, "ZINC TOKEN 0.10", "item", confidence=0.55),
    decision(7, "CEDAR BLOCK 4.00", "item"),
    decision(8, "SUBTOTAL 7.10", "subtotal"),
    decision(9, "TAX 0.00", "tax"),
    decision(10, "TOTAL 7.10", "total"),
    decision(11, "THANK YOU", "ignored"),
]


def test_sends_unused_and_low_confidence_item_lines_only():
    # The two lines before the first item row are considered (line 3 is
    # unused there); the store, settled item rows and everything from the
    # subtotal down are left out.
    assert select_uncertain_lines(OCR, DECISIONS) == (3, 6, 7)


def test_line_just_before_first_item_is_considered():
    lines = OCR.splitlines()
    lines[2] = "SMOKY QUARTZ 2.35"  # a priced row the parser missed above the first item
    decisions = [dict(d) for d in DECISIONS]
    decisions[2] = decision(3, "SMOKY QUARTZ 2.35", "ignored")
    assert select_uncertain_lines("\n".join(lines), decisions) == (3, 6, 7)


def test_missing_item_candidates_are_sent():
    decisions = [dict(d) for d in DECISIONS]
    decisions[4] = decision(5, "QUARTZ PEBBLE", "missing_item_candidate")
    assert 6 in select_uncertain_lines(OCR, decisions)


def test_without_decisions_every_line_is_sent():
    assert select_uncertain_lines(OCR, []) == tuple(range(1, 13))


def test_nothing_uncertain_sends_the_item_area():
    decisions = [dict(d) for d in DECISIONS]
    decisions[2] = decision(3, "123 ANY STREET", "store")
    decisions[4] = decision(5, "QUARTZ PEBBLE 0.00", "item")
    decisions[5] = decision(6, "ZINC TOKEN 0.10", "item")
    assert select_uncertain_lines(OCR, decisions) == (2, 3, 4, 5, 6, 7, 8)


def test_mostly_uncertain_sends_the_whole_item_area():
    decisions = [d if d["role"] != "item" or d["index"] == 4
                 else decision(d["index"], d["text"], "ignored") for d in DECISIONS]
    decisions[1] = decision(2, "10/05/2026", "ignored")  # 5 of 7 area lines uncertain
    assert select_uncertain_lines(OCR, decisions) == (2, 3, 4, 5, 6, 7, 8)


def test_walmart_faded_rows_send_fewer_lines_than_the_receipt():
    fixture = next(f for f in discover_fixtures() if f.merchant == "walmart")
    parsed = parse_receipt(list(fixture.lines))
    text = "\n".join(line.text for line in fixture.lines)
    chosen = select_uncertain_lines(text, [asdict(d) for d in parsed.decisions])
    lines = text.splitlines()
    assert 0 < len(chosen) < len(lines)
    sent = [lines[number - 1] for number in chosen]
    # The unread product rows are among the lines sent.
    assert any("CHEESECAKE" in line for line in sent)
    assert any("AVOCADO" in line for line in sent)
