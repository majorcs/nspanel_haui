"""Tests for text drawn straight onto the display with ``xstr``."""

from custom_components.nspanel_haui.haui.abstract.haui_base import HAUIBase
from custom_components.nspanel_haui.haui.utils.draw_text import (
    ALIGN_START,
    TRANSPARENT,
    Rect,
    bold_xstr,
    fit,
    xstr,
)

BOX = Rect(10, 20, 100, 30)


def test_xstr_names_the_rectangle_font_colours_and_alignment():
    assert xstr(BOX, "Hi", 1, 65535, 0, xcen=ALIGN_START) == (
        'xstr 10,20,100,30,1,65535,0,0,1,1,"Hi"'
    )


def test_quotes_backslashes_and_line_breaks_cannot_end_the_text_early():
    assert xstr(BOX, 'a"b\\c\nd', 1, 0, 0).endswith(r',"a\"b\\c d"')


def test_bold_draws_three_more_transparent_copies_beside_the_first():
    commands = bold_xstr(BOX, "12:34", 5, 1, 2)

    assert len(commands) == 4
    assert commands[0].startswith("xstr 10,20,")
    assert [c.split(",")[:2] for c in commands[1:]] == [
        ["xstr 11", "20"],
        ["xstr 12", "20"],
        ["xstr 10", "21"],
    ]
    assert all(c.split(",")[9] == str(TRANSPARENT) for c in commands[1:])


def test_fit_cuts_text_wider_than_its_rectangle():
    text = "a very long line that cannot fit into a hundred pixels"

    cut = fit(text, 1, BOX)

    assert cut != text
    assert cut.endswith("..")
    assert fit("", 1, BOX) == ""


def test_a_batch_keeps_every_drawing_even_when_its_text_holds_an_equals_sign():
    commands = [
        'xstr 0,0,10,10,1,0,0,1,1,1,"a=1"',
        'xstr 0,0,10,10,1,0,0,1,1,1,"a=2"',
        "fill 0,0,5,5,0",
    ]

    assert HAUIBase._dedup_commands(commands) == commands
