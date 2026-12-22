"""Make the Start and Stop shortcut icons for the Windows installer (RL-113).

Each icon is the TalliUpper mascot (installer/talliupper.ico) with a sign in
the bottom-right corner:

* installer/talliupper-start.ico: green circle with the word GO.
* installer/talliupper-stop.ico: red octagon (a stop sign) with the word STOP.

The words, plus the different shapes, mean the icons can be told apart
without seeing color. The sign gets bigger as the icon gets smaller, so the
word stays readable in the Start menu (24 and 32 px). At 16 px a word can't
be read, so the signs keep only their shape there: a play arrow for Go and a
white bar for Stop.

Run again after changing talliupper.ico (needs Pillow and a bold font:
Arial Bold on Windows, Liberation Sans Bold or DejaVu Sans Bold elsewhere):

    python scripts/make_shortcut_icons.py
"""

from __future__ import annotations

import math
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

INSTALLER = Path(__file__).resolve().parents[1] / "installer"
SIZES = (16, 24, 32, 48, 64, 128, 256)
SUPERSAMPLE = 4  # shapes are drawn large, then shrunk, for smooth edges

GREEN = (18, 135, 52, 255)
RED = (200, 24, 34, 255)
WHITE = (255, 255, 255, 255)

# Share of the icon's width the sign covers, by icon size.
SIGN_SHARE = {16: 0.75, 24: 0.9, 32: 0.88, 48: 0.68, 64: 0.66, 128: 0.62, 256: 0.62}

FONT_CANDIDATES = (
    Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "arialbd.ttf",
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/Library/Fonts/Arial Bold.ttf"),
)


def _font_path() -> Path:
    for path in FONT_CANDIDATES:
        if path.exists():
            return path
    raise SystemExit("No bold font found; install Liberation Sans or DejaVu Sans.")


def _octagon(cx: float, cy: float, r: float) -> list[tuple[float, float]]:
    return [
        (cx + r * math.cos(math.radians(22.5 + 45 * i)), cy + r * math.sin(math.radians(22.5 + 45 * i)))
        for i in range(8)
    ]


def _sign(kind: str, size: int) -> tuple[Image.Image, tuple[float, float, float]]:
    """The sign shape on a transparent canvas, and its centre and inner radius."""
    big = size * SUPERSAMPLE
    layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    r = big * SIGN_SHARE[size] / 2
    cx = cy = big - r
    rim = max(r * 0.09, SUPERSAMPLE * 0.75)
    inner = r - rim
    if kind == "stop":
        draw.polygon(_octagon(cx, cy, r), fill=WHITE)
        draw.polygon(_octagon(cx, cy, inner), fill=RED)
    else:
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=WHITE)
        draw.ellipse((cx - inner, cy - inner, cx + inner, cy + inner), fill=GREEN)
    if size <= 16:
        # Too small for a word: keep a simple white symbol.
        t = inner * 0.5
        if kind == "stop":
            draw.rectangle((cx - t, cy - t * 0.38, cx + t, cy + t * 0.38), fill=WHITE)
        else:
            draw.polygon([(cx - t * 0.7, cy - t), (cx - t * 0.7, cy + t), (cx + t * 1.05, cy)], fill=WHITE)
    small = layer.resize((size, size), Image.LANCZOS)
    return small, (cx / SUPERSAMPLE, cy / SUPERSAMPLE, inner / SUPERSAMPLE)


def _draw_word(image: Image.Image, word: str, centre: tuple[float, float, float]) -> None:
    """Write the word as large as fits inside the sign, at the icon's own size."""
    cx, cy, inner = centre
    # Width available across the middle of the sign.
    max_width = inner * (1.72 if len(word) > 2 else 1.5)
    font_file = str(_font_path())
    draw = ImageDraw.Draw(image)
    font_size = int(inner * 2)
    while font_size > 4:
        font = ImageFont.truetype(font_file, font_size)
        left, top, right, bottom = draw.textbbox((0, 0), word, font=font)
        if right - left <= max_width and bottom - top <= inner * 1.2:
            break
        font_size -= 1
    left, top, right, bottom = draw.textbbox((0, 0), word, font=font)
    x = cx - (right - left) / 2 - left
    y = cy - (bottom - top) / 2 - top
    draw.text((round(x), round(y)), word, font=font, fill=WHITE)


def make_icon(kind: str) -> Path:
    word = "STOP" if kind == "stop" else "GO"
    base = Image.open(INSTALLER / "talliupper.ico")
    frames = []
    for size in SIZES:
        base.size = (size, size)  # pick that size from the .ico
        frame = base.convert("RGBA").resize((size, size), Image.LANCZOS)
        sign, centre = _sign(kind, size)
        frame = Image.alpha_composite(frame, sign)
        if size > 16:
            _draw_word(frame, word, centre)
        frames.append(frame)
    out = INSTALLER / f"talliupper-{kind}.ico"
    frames[-1].save(out, format="ICO", sizes=[(s, s) for s in SIZES], append_images=frames[:-1])
    return out


if __name__ == "__main__":
    for kind in ("start", "stop"):
        print(f"Wrote {make_icon(kind)}")
