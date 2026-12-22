"""Put several screenshots of one receipt in top-to-bottom order (RL-124).

A phone's photo picker does not always hand over images in the order the
person meant. On 12/13 a Walmart app order arrived as IMG_9890, IMG_9887,
IMG_9884, IMG_9881, ... and was read in that order, so the page's summary came
first and most products were lost.

Screenshots are numbered in the order they were taken (IMG_9881, IMG_9882,
...), so the file number is the most reliable order. The time stored in the
image is used only when the names carry no usable number; it is missing on
some files (an edited or shared screenshot loses it). When neither works, the
picked order is kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO
from typing import Sequence

from PIL import Image

_NUMBER = re.compile(r"(\d+)")
_EXIF_DATETIME_ORIGINAL = 36867
_EXIF_DATETIME = 306
_EXIF_IFD = 34665

BY_PICK = "picked"
BY_NAME = "file name"
BY_TIME = "time taken"


@dataclass(frozen=True, slots=True)
class UploadOrder:
    order: tuple[int, ...]  # indexes into the uploaded list, in reading order
    method: str  # BY_NAME, BY_TIME or BY_PICK

    @property
    def changed(self) -> bool:
        return self.order != tuple(range(len(self.order)))


def _natural_key(name: str) -> tuple:
    stem = name.rsplit(".", 1)[0].casefold()
    return tuple(int(part) if part.isdigit() else part for part in _NUMBER.split(stem))


def _shape(name: str) -> str:
    """The name with its digits removed: IMG_9881.png -> img_.png."""

    return _NUMBER.sub("#", name.casefold())


def _time_taken(data: bytes) -> str | None:
    try:
        with Image.open(BytesIO(data)) as image:
            exif = image.getexif()
            stamp = exif.get_ifd(_EXIF_IFD).get(_EXIF_DATETIME_ORIGINAL) or exif.get(
                _EXIF_DATETIME
            )
    except Exception:
        return None
    if not stamp:
        return None
    stamp = str(stamp).strip("\x00 ")
    return stamp or None


def receipt_upload_order(files: Sequence[tuple[str, bytes]]) -> UploadOrder:
    """Return the reading order for several images of one receipt.

    ``files`` are ``(file name, bytes)`` in the order the browser gave them.
    PDFs keep the picked order: their pages are already in order.
    """

    picked = tuple(range(len(files)))
    if len(files) < 2 or any(name.lower().endswith(".pdf") for name, _ in files):
        return UploadOrder(picked, BY_PICK)

    names = [name for name, _ in files]
    same_shape = len({_shape(name) for name in names}) == 1
    if (
        same_shape
        and all(_NUMBER.search(name) for name in names)
        and len({_natural_key(name) for name in names}) == len(names)
    ):
        order = tuple(sorted(picked, key=lambda index: _natural_key(names[index])))
        return UploadOrder(order, BY_NAME)

    times = [_time_taken(data) for _, data in files]
    if all(times) and len(set(times)) == len(times):
        order = tuple(sorted(picked, key=lambda index: times[index]))
        return UploadOrder(order, BY_TIME)

    return UploadOrder(picked, BY_PICK)
