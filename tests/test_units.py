import pytest

from specguard.extract import _range_value
from specguard.units import clean_text, parse_number, parse_unit


def test_absolute_max_value_column():
    assert _range_value("\u00b120") == ("-20", "20")
    assert _range_value("-55 to 175") == ("-55", "175")
    assert _range_value("100") == (None, "100")


def test_numbers():
    assert parse_number("1.45") == 1.45
    assert parse_number("\u201120") == -20  # Infineon minus sign
    assert parse_number("\u2011") is None   # Infineon 'no value'
    assert parse_number("") is None
    with pytest.raises(ValueError):
        parse_number("abc")


def test_units():
    assert parse_unit("mΩ") == ("Ω", 1e-3)
    assert parse_unit("mOhm") == ("Ω", 1e-3)
    assert parse_unit("\u03bcA") == ("A", 1e-6)  # Greek mu
    assert parse_unit("\u00b5A") == ("A", 1e-6)  # micro sign, looks identical
    assert parse_unit("K/W") == ("K/W", 1.0)
    assert parse_unit("MHz") == ("Hz", 1e6)
    assert parse_unit("bananas") is None


def test_ir_style_text():
    assert parse_number("\u2013\u2013\u2013") is None           # IR: '–––' = no value
    assert clean_text("m\uf057\uf020") == "m\u03a9 "            # Symbol-font Ω
    assert clean_text("Pulsed Drain Current \uf081") == "Pulsed Drain Current "  # footnote glyph dropped
    assert parse_unit("mV/\u00b0C") == ("V/\u00b0C", 1e-3)


def test_footnote_marks_on_values():
    from specguard.extract import _strip_footnote
    assert _strip_footnote("151)") == "15"        # Infineon
    assert _strip_footnote("12.6 b, c") == "12.6"  # Vishay
    assert _strip_footnote("60 a") == "60"
    assert _strip_footnote("1.45") == "1.45"


def test_two_numbers_are_not_one():
    with pytest.raises(ValueError):
        parse_number("1 400")                    # TI: min 1 and max 400 kHz in one cell, not 1400
    assert parse_number("- 20") == -20
