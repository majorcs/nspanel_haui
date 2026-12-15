"""Text drawn straight onto the display with ``xstr``, outside any widget.

A widget's rectangle is fixed in the TFT; ``xstr`` writes a line of text into any
rectangle of the current page, in any of the display's fonts, so a page can lay out
readings where no widget stands. The display keeps none of it: a page switch or a
widget repaint covers it, so a page that draws this way draws everything again when
it renders.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from .text import TextBox, fit_line

#: ``xcen`` / ``ycen`` values.
ALIGN_START = 0
ALIGN_CENTER = 1
ALIGN_END = 2

#: ``sta``: 1 paints the rectangle in the background colour first, 3 draws only the glyphs.
SOLID = 1
TRANSPARENT = 3

#: Where the extra copies of a bold text go: the display has no bold face, and a text
#: drawn again one and two pixels to the right and one down reads as one.
BOLD_OFFSETS = ((1, 0), (2, 0), (0, 1))


class Rect(NamedTuple):
    """A rectangle of the display, in pixels."""

    x: int
    y: int
    w: int
    h: int


def _escape(text: str) -> str:
    """The text as a Nextion string literal's content: one line, ``\\`` and ``"`` escaped."""
    line = " ".join(str(text).splitlines())
    return re.sub(r"\\", r"\\\\", line).replace('"', '\\"')


def fit(text: str, font: int, rect: Rect) -> str:
    """The text cut to what *rect* shows on one line, ending in ``..`` when cut."""
    if not text:
        return ""
    # Nothing stores the text, so only its width limits it; the byte limit is the
    # length of a serial command's literal, which no line of a 480 px display reaches.
    return fit_line([text], font, TextBox(rect.w, rect.h, 0, 255))


def xstr(
    rect: Rect,
    text: str,
    font: int,
    color: int,
    background: int,
    *,
    xcen: int = ALIGN_CENTER,
    ycen: int = ALIGN_CENTER,
    sta: int = SOLID,
) -> str:
    """One ``xstr`` command.

    Args:
        rect: Where the text goes; with ``SOLID`` the whole rectangle is painted.
        text: The line to draw, already fitted to the rectangle.
        font: Font id (``design.md`` lists them).
        color: Text colour, RGB565.
        background: Colour the rectangle is painted in with ``SOLID``, RGB565.
        xcen: Horizontal alignment in the rectangle.
        ycen: Vertical alignment in the rectangle.
        sta: ``SOLID`` or ``TRANSPARENT``.

    Returns:
        str: The display command.
    """
    x, y, w, h = rect
    return f'xstr {x},{y},{w},{h},{font},{color},{background},{xcen},{ycen},{sta},"{_escape(text)}"'


def bold_xstr(
    rect: Rect,
    text: str,
    font: int,
    color: int,
    background: int,
    *,
    xcen: int = ALIGN_CENTER,
    ycen: int = ALIGN_CENTER,
) -> list[str]:
    """A text drawn thicker than its font: once solid, then again at ``BOLD_OFFSETS``.

    The copies draw only their glyphs, so they thicken the first one without painting
    over it. Each copy keeps the rectangle's size, so a replay keeps one of each.
    """
    commands = [xstr(rect, text, font, color, background, xcen=xcen, ycen=ycen)]
    for dx, dy in BOLD_OFFSETS:
        moved = Rect(rect.x + dx, rect.y + dy, rect.w, rect.h)
        commands.append(
            xstr(moved, text, font, color, background, xcen=xcen, ycen=ycen, sta=TRANSPARENT)
        )
    return commands
