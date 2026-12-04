"""When to offer the local AI second opinion, and which OCR lines to send (RL-80).

Nothing here calls the model or changes a receipt. ``second_opinion_reasons``
says why a receipt looks shaky (or returns nothing for a clean one), and
``select_uncertain_lines`` picks the OCR lines the parser was unsure about so
a slow computer only has to read those.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
import re

from receipt_reader.parser import (
    printed_count_matches,
    printed_item_count,
    purchased_unit_count,
)
from receipt_reader.review import is_gratuity_item_name


# Offer the second opinion below this overall confidence score. Chosen against
# tests/receipt_library (see docs/LOCAL_AI_EXPERIMENT.md, "When it is offered"):
# clean receipts score 0.95-0.98; a receipt missing only its date scores about
# 0.90 (the model cannot help with a date); any math mismatch costs 0.12, which
# puts even a clear photo near 0.85.
LOW_CONFIDENCE_CUTOFF = 0.88
# An OCR line read with less certainty than this is always sent to the model,
# even when the parser used it.
LOW_LINE_CONFIDENCE = 0.80
# If most of the item area is uncertain, sending the whole area is simpler for
# the model than an excerpt full of gaps.
WHOLE_AREA_SHARE = 0.7
MONEY_TOLERANCE = Decimal("0.02")

# Parser roles that mean "this line was understood". Anything else, including
# "ignored", "missing_item_candidate" and "missing_item_support", is uncertain.
SETTLED_ROLES = frozenset({
    "item", "item_description", "item name", "item_metadata", "discount",
    "gratuity", "subtotal", "supplemental_subtotal", "taxable_total", "tax", "total",
    "store", "date", "void",
})
ITEM_ROLES = frozenset({
    "item", "item_description", "item name", "item_metadata", "discount",
    "gratuity", "missing_item_candidate", "missing_item_support",
})
SUMMARY_ROLES = frozenset({"subtotal", "total"})


def _money(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return None if amount.is_nan() else amount


def second_opinion_reasons(
    receipt: Mapping[str, object], ocr_text: str,
) -> tuple[str, ...]:
    """Plain reasons to offer a second opinion; empty when the receipt looks fine.

    Uses the parser's own confidence score plus two checks the user can verify
    on the photo: the item rows add up to the printed subtotal, and the number
    of rows matches a printed item count.
    """

    if not ocr_text.strip():
        return ()
    reasons: list[str] = []
    confidence = _money(receipt.get("confidence"))
    if confidence is not None and confidence < Decimal(str(LOW_CONFIDENCE_CUTOFF)):
        reasons.append(
            f"The reading confidence is {float(confidence):.0%}, below "
            f"{LOW_CONFIDENCE_CUTOFF:.0%}."
        )
    items = [item for item in receipt.get("items") or [] if isinstance(item, Mapping)]
    subtotal = _money(receipt.get("subtotal"))
    if items and subtotal is not None:
        item_sum = sum(
            (_money(item.get("line_total")) or Decimal("0") for item in items),
            Decimal("0"),
        )
        # A charged tip can sit outside the printed subtotal (see the parser).
        tips = sum(
            (_money(item.get("line_total")) or Decimal("0")
             for item in items if is_gratuity_item_name(item.get("name"))),
            Decimal("0"),
        )
        if min(abs(subtotal - item_sum), abs(subtotal - (item_sum - tips))) > MONEY_TOLERANCE:
            reasons.append(
                f"The item rows add up to ${item_sum:.2f}, but the printed "
                f"subtotal is ${subtotal:.2f}."
            )
    expected = printed_item_count(ocr_text)
    purchased = [
        item for item in items if not is_gratuity_item_name(item.get("name"))
    ]
    units = purchased_unit_count(item.get("quantity") for item in purchased)
    if expected is not None and not printed_count_matches(expected, len(purchased), units):
        reasons.append(
            f"The receipt says {expected} items, but {len(purchased)} item rows "
            "were found."
        )
    return tuple(reasons)


def _normalize(text: str) -> str:
    return " ".join(str(text).upper().split())


def _contains(haystack: str, needle: str) -> bool:
    if not needle:
        return False
    pattern = r"(?<![A-Z0-9])" + re.escape(needle) + r"(?![A-Z0-9])"
    return re.search(pattern, haystack) is not None


def _map_to_decisions(
    lines: Sequence[str], decisions: Sequence[Mapping[str, object]],
) -> list[Mapping[str, object] | None]:
    """Find the parser decision that used each OCR line, if any.

    The parser joins OCR pieces that share a row, so a decision's text
    contains the text of every line it used. The search moves forward through
    the receipt and only looks back when nothing ahead matches.
    """

    texts = [_normalize(str(decision.get("text") or "")) for decision in decisions]
    mapped: list[Mapping[str, object] | None] = []
    pointer = 0
    for line in lines:
        needle = _normalize(line)
        order = [*range(pointer, len(texts)), *range(0, pointer)]
        match = next((index for index in order if _contains(texts[index], needle)), None)
        if match is None:
            mapped.append(None)
            continue
        mapped.append(decisions[match])
        pointer = match
    return mapped


def select_uncertain_lines(
    ocr_text: str, line_decisions: Sequence[Mapping[str, object]],
) -> tuple[int, ...]:
    """1-based OCR line numbers worth a second look.

    Looks at the item area (from just before the first item row to the
    subtotal or total) and keeps lines the parser did not use, plus lines it
    used but OCR read with low confidence. When nothing there stands out, or
    most of the area is uncertain anyway, the whole item area is returned.
    Without parser decisions every line is returned.
    """

    lines = ocr_text.splitlines()
    every_line = tuple(number for number, text in enumerate(lines, 1) if text.strip())
    if not line_decisions:
        return every_line
    mapped = _map_to_decisions(lines, line_decisions)

    def role(index: int) -> str:
        decision = mapped[index]
        return str(decision.get("role") or "") if decision is not None else ""

    item_lines = [index for index in range(len(lines)) if role(index) in ITEM_ROLES]
    start = max(0, item_lines[0] - 2) if item_lines else 0
    end = next(
        (index for index in range(start, len(lines))
         if role(index) in SUMMARY_ROLES and (not item_lines or index > item_lines[0])),
        len(lines),
    )
    area = [index for index in range(start, end) if lines[index].strip()]
    if not area:
        return every_line

    def uncertain(index: int) -> bool:
        decision = mapped[index]
        if decision is None or role(index) not in SETTLED_ROLES:
            return True
        try:
            confidence = float(decision.get("confidence", 1.0))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return True
        return confidence < LOW_LINE_CONFIDENCE

    chosen = [index for index in area if uncertain(index)]
    if not chosen or len(chosen) >= WHOLE_AREA_SHARE * len(area):
        chosen = area
    return tuple(index + 1 for index in chosen)
