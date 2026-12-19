"""Number and unit parsing.

Datasheets print values like "‑20", "1.45" and units like "mΩ", "μA".
We convert every value to its SI base unit (Ω, A, ...) so that values from
different datasheets can be compared directly.
"""

# Datasheets use several different dash characters. U+2011 (non-breaking hyphen)
# is used by Infineon both as "no value" and as a minus sign.
DASHES = "\u2011\u2010\u2012\u2013\u2014\u2212"

PREFIXES = {
    "p": 1e-12, "n": 1e-9, "\u03bc": 1e-6, "\u00b5": 1e-6, "u": 1e-6,
    "m": 1e-3, "k": 1e3, "M": 1e6, "G": 1e9,
}
BASE_UNITS = {"V", "A", "W", "\u03a9", "F", "C", "s", "S", "J", "Hz", "K/W", "\u00b0C/W", "\u00b0C", "%"}
ALIASES = {"Ohm": "\u03a9", "ohm": "\u03a9", "\u2126": "\u03a9", "degC": "\u00b0C"}


def normalize_dashes(text: str) -> str:
    for d in DASHES:
        text = text.replace(d, "-")
    return text


def parse_number(text: str | None) -> float | None:
    """'1.45' -> 1.45, '‑20' -> -20.0, '‑' or '' -> None. Raises ValueError on junk."""
    if text is None:
        return None
    text = normalize_dashes(text).strip()
    if text in ("", "-"):
        return None
    return float(text)


def parse_unit(unit: str) -> tuple[str, float] | None:
    """'mΩ' -> ('Ω', 1e-3). Returns None if the unit is unknown."""
    unit = ALIASES.get(unit.strip(), unit.strip())
    for alias, real in ALIASES.items():
        unit = unit.replace(alias, real)
    if unit in BASE_UNITS:
        return unit, 1.0
    if len(unit) > 1 and unit[0] in PREFIXES and unit[1:] in BASE_UNITS:
        return unit[1:], PREFIXES[unit[0]]
    return None
