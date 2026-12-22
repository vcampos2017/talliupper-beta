"""Put several images of one receipt in order from what they show (RL-125).

Like puzzle pieces, the images of a long receipt or a scrolled order page fit
together:

* the bottom rows of one image are often repeated at the top of the next
  (an overlap), which links those two images;
* one image holds the start (store header, "57 items delivered", address or
  phone) and one holds the end (Subtotal, Tax, Total, Payment);
* phone screenshots show the time in the status bar, which goes up as the
  person scrolls.

Talli reads every image once, then uses these clues to order them. Pieces that
an overlap links stay together. The start piece goes first and the end piece
last; the other pieces keep the status-bar time order, and then the order they
arrived in (RL-124 already sorts uploads by file number). Without clear clues
the arrival order is kept.

Rows that two linked images both show are removed once. Rows repeated
elsewhere stay: buying two of something is real.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from .local_ocr import OcrLine

_STATUS_BAR = re.compile(r"^\s*(?P<hour>\d{1,2}):(?P<minute>\d{2})(?!\d)(?!.*\$)")
_INTERFACE = re.compile(
    r"\bREVIEW\s+ITEM\b|^\s*\+?\s*ADD\s*$|^\s*\$\s?\d{1,5}\.\d{2}\s*$", re.IGNORECASE
)
_START = re.compile(
    r"\b\d+\s+ITEMS?\s+(?:DELIVERED|SHOPPED)\b|"
    r"\(?\b\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b|"
    r"\b[A-Z]{2}\.?,?\s*\d{5}(?:-\d{4})?\s*$|"
    r"\bWELCOME\b",
    re.IGNORECASE,
)
# A printed summary row: the label and its amount, or the payment block.
_END = re.compile(
    r"\b(?:SUB\s*-?\s*TOTAL|TOTAL|TAX(?:ES)?|CHANGE\s+DUE)\b.*\d\.\d{2}\s*[A-Z]{0,2}\s*$|"
    r"\bPAYMENT\s+METHOD\b",
    re.IGNORECASE,
)
# App pages that follow the last product (delivery survey, help menu).
_AFTER_ITEMS = re.compile(
    r"\bHOW\s+WAS\s+YOUR\b|\bHOW\s+CAN\s+WE\s+HELP\b|\bSTART\s+A\s+RETURN\b",
    re.IGNORECASE,
)
_MATCH_RATIO = 0.86
# A repeated block must carry real content, not only "Qty 1" rows.
_DISTINCT_CHARS = 12
_MIN_BLOCK_CHARS = 20


@dataclass(frozen=True, slots=True)
class PageOrder:
    order: tuple[int, ...]  # indexes into the given pages, in reading order
    # (earlier page, later page) -> lines of the later page repeated from
    # the earlier one, to drop when the pages are joined.
    overlaps: dict[tuple[int, int], tuple[OcrLine, ...]]

    @property
    def changed(self) -> bool:
        return self.order != tuple(range(len(self.order)))


def _key(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "", text.upper())


def _repeated_header_keys(pages: list[list[OcrLine]]) -> set[str]:
    """Lines printed at the top of most images (an app's page title)."""

    if len(pages) < 3:
        return set()
    counts = Counter(
        key
        for lines in pages
        for key in {_key(line.text) for line in lines[:4]}
        if key
    )
    return {key for key, count in counts.items() if count >= max(3, len(pages) // 2)}


def _content(lines: list[OcrLine], header_keys: set[str]) -> list[OcrLine]:
    """The page's own rows, without phone and app clutter."""

    return [
        line
        for line in lines
        if _key(line.text)
        and not _STATUS_BAR.match(line.text)
        and not _INTERFACE.search(line.text)
        and _key(line.text) not in header_keys
    ]


def _same_row(left: str, right: str) -> bool:
    a, b = _key(left), _key(right)
    if not a or not b:
        return False
    if a == b:
        return True
    return SequenceMatcher(None, a, b).ratio() >= _MATCH_RATIO


def _overlap(earlier: list[OcrLine], later: list[OcrLine], maximum: int = 40) -> int:
    """How many trailing rows of ``earlier`` open ``later``."""

    largest = min(maximum, len(earlier), len(later))
    for size in range(largest, 1, -1):
        tail = earlier[-size:]
        head = later[:size]
        if not all(_same_row(a.text, b.text) for a, b in zip(tail, head)):
            continue
        keys = [_key(line.text) for line in head]
        if sum(len(key) for key in keys) < _MIN_BLOCK_CHARS:
            continue
        if not any(len(key) >= _DISTINCT_CHARS for key in keys):
            continue
        return size
    return 0


def _clock_minutes(lines: list[OcrLine]) -> int | None:
    for line in lines[:3]:
        match = _STATUS_BAR.match(line.text)
        if match:
            return int(match.group("hour")) % 12 * 60 + int(match.group("minute"))
    return None


def order_pages(pages: list[list[OcrLine]]) -> PageOrder:
    """Return the reading order of several OCR'd images of one receipt."""

    count = len(pages)
    given = tuple(range(count))
    if count < 2:
        return PageOrder(given, {})

    header_keys = _repeated_header_keys(pages)
    content = [_content(lines, header_keys) for lines in pages]

    # 1. Overlap links: each page has at most one page before and after it.
    candidates = []
    for a in range(count):
        for b in range(count):
            if a != b and (size := _overlap(content[a], content[b])):
                candidates.append((size, -abs(b - a - 1), a, b))
    candidates.sort(reverse=True)
    next_of: dict[int, int] = {}
    previous_of: dict[int, int] = {}
    overlaps: dict[tuple[int, int], tuple[OcrLine, ...]] = {}
    for size, _, a, b in candidates:
        if a in next_of or b in previous_of:
            continue
        # Never close a loop.
        cursor = b
        while cursor in next_of:
            cursor = next_of[cursor]
        if cursor == a:
            continue
        next_of[a] = b
        previous_of[b] = a
        overlaps[(a, b)] = tuple(content[b][:size])

    # 2. Linked pages form pieces.
    pieces: list[list[int]] = []
    for page in given:
        if page in previous_of:
            continue
        piece = [page]
        while piece[-1] in next_of:
            piece.append(next_of[piece[-1]])
        pieces.append(piece)

    # 3. Start and end pieces, then the clock, then the given order.
    def has(pattern: re.Pattern[str], page: int, where: slice) -> bool:
        return any(pattern.search(line.text) for line in content[page][where])

    clocks = [_clock_minutes(lines) for lines in pages]
    use_clock = all(clock is not None for clock in clocks)

    def piece_key(piece: list[int]) -> tuple:
        is_end = has(_END, piece[-1], slice(None))
        is_start = has(_START, piece[0], slice(0, 8)) and not is_end
        clock = clocks[piece[0]] if use_clock else 0
        after_items = has(_AFTER_ITEMS, piece[-1], slice(None))
        tier = 0 if is_start else 3 if is_end else 2 if after_items else 1
        return (tier, clock, piece[0])

    pieces.sort(key=piece_key)
    order = tuple(page for piece in pieces for page in piece)
    return PageOrder(order, {key: value for key, value in overlaps.items()})
