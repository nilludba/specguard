"""Fallback for parameter tables drawn without ruling lines (Analog Devices, some Microchip).

pdfplumber's table finder needs lines or boxes. When a page has none it can use, we read the
table from text positions instead:
1. find the header line: 'Symbol ... Min Typ Max Unit'
2. group characters into visual lines (subscripts attach to the line above them)
3. cut each line into columns at the midpoints between the header words

Symbol rule (Analog Devices): a symbol on a row without values ('VOS') applies to the indented
sub-rows below it ('AD8608  20 75 µV'). A row at normal indent without a symbol does not inherit
one (TI 'Peak pullup current' has no symbol), so it is skipped.

Only used for pages where the table-based extractor found nothing.
"""
import re

from .models import Parameter
from .units import clean_text, parse_number, parse_unit

HEADER = {"symbol": ("symbol", "sym"), "conditions": ("conditions", "test"),
          "min": ("min",), "typ": ("typ",), "max": ("max",), "unit": ("unit",)}


def _header(words: list[dict]) -> tuple[dict[str, tuple[float, float]], float] | None:
    """(x0, x1) of each header word, and the header's bottom y, or None."""
    lines: dict[int, list[dict]] = {}
    for w in words:
        lines.setdefault(round(w["top"] / 3), []).append(w)
    for ws in lines.values():
        found = {}
        for w in ws:
            t = w["text"].lower().rstrip(".")
            for key, names in HEADER.items():
                if key not in found and (t in names or t.rstrip("s") in names):  # 'Units' = 'Unit'
                    found[key] = (w["x0"], w["x1"])
        if {"symbol", "unit", "max"} <= found.keys() and found.keys() & {"min", "typ"}:
            return found, max(w["bottom"] for w in ws)
    return None


def _lines(chars: list[dict]) -> list[list[dict]]:
    if not chars:
        return []
    sizes = sorted(c["size"] for c in chars)
    median = sizes[len(sizes) // 2]
    main = sorted((c for c in chars if c["size"] >= 0.85 * median), key=lambda c: c["top"])
    lines: list[list[dict]] = []
    for c in main:
        if lines and abs(lines[-1][0]["top"] - c["top"]) < 2:
            lines[-1].append(c)
        else:
            lines.append([c])
    for c in (c for c in chars if c["size"] < 0.85 * median):
        above = [ln for ln in lines if ln[0]["top"] <= c["top"]]
        if above:
            above[-1].append(c)
    return lines


def _text(chars: list[dict]) -> str:
    chars = sorted(chars, key=lambda c: c["x0"])
    out = ""
    for prev, c in zip([None, *chars], chars):
        if prev is not None and c["x0"] - prev["x1"] > 0.2 * c["size"]:
            out += " "
        out += c["text"]
    return clean_text(out).strip()


def extract_text_table(page, part: str, page_no: int) -> list[Parameter]:
    words = page.extract_words()
    found = _header(words)
    if not found:
        return []
    heads, top = found
    order = sorted(heads, key=lambda k: heads[k][0])
    # Text columns (Symbol, Conditions) are left-aligned under their header word, and condition
    # text runs far right of it, so a column starts at its header's left edge. Number columns are
    # centred: they start halfway between the previous number header and this one.
    starts = {}
    for i, key in enumerate(order):
        x0 = heads[key][0]
        prev = order[i - 1] if i else None
        if key in ("min", "typ", "max", "unit") and prev in ("min", "typ", "max"):
            starts[key] = (heads[prev][1] + x0) / 2
        elif key in ("min", "typ", "max", "unit"):
            starts[key] = x0 - 8
        else:
            starts[key] = x0 - 2
    edges = {k: (starts[k], starts[order[i + 1]] if i + 1 < len(order) else page.width)
             for i, k in enumerate(order)}
    param_hi = starts[order[0]]
    body = [c for c in page.chars if c["top"] > top + 1]

    params: list[Parameter] = []
    parent = None  # (symbol, name x0) of the last row that printed a symbol
    unit_prev = ""
    for line in _lines(body):
        cols = {k: _text([c for c in line if lo <= (c["x0"] + c["x1"]) / 2 < hi]) for k, (lo, hi) in edges.items()}
        name_chars = [c for c in line if (c["x0"] + c["x1"]) / 2 < param_hi]
        name = _text(name_chars)
        x0 = min((c["x0"] for c in name_chars), default=None)
        symbol = re.sub(r"\s+", "", cols.get("symbol", ""))
        values = {k: cols.get(k, "") for k in ("min", "typ", "max")}
        if re.match(r"(?i)(note|rev\.|\d+\)|\(\d\))", name) or re.search(r"Rev\. \w+ \| Page", _text(line)):
            break  # footnotes or page footer: the table has ended
        if symbol and not any(values.values()):
            parent = (symbol, x0 if x0 is not None else 0)  # 'VOS' heading its sub-rows
            continue
        if not any(values.values()):
            if name.isupper() or not name:
                parent = None if name.isupper() else parent  # section title ends a symbol group
            continue
        issues = []
        if not symbol:
            if parent and (x0 is None or x0 > parent[1] + 2):
                symbol = parent[0]
            else:
                continue  # a row with its own name but no symbol: we cannot know its symbol
        else:
            parent = (symbol, x0 if x0 is not None else 0)
        unit = cols.get("unit", "").replace(" ", "") or unit_prev
        unit_prev = unit
        parsed = parse_unit(unit)
        scale = parsed[1] if parsed else 1.0
        p = Parameter(part=part, page=page_no, symbol=symbol, unit=unit,
                      base_unit=parsed[0] if parsed else None, name=name,
                      conditions=cols.get("conditions", ""), issues=issues)
        raw_all = " ".join(values.values())
        if re.search(r"[*\u00d7<>]|V\s*\+|VCC|VDD|VSS|VREF", raw_all):
            p.issues.append("limit is an expression, not a number")
        for key, raw in values.items():
            raw = raw.strip()
            if raw.startswith("\u00b1") and key != "typ":
                try:
                    v = parse_number(raw[1:])
                    p.min, p.max = -v * scale, v * scale
                    continue
                except ValueError:
                    pass
            try:
                num = parse_number(raw.lstrip("\u00b1") or None)
            except ValueError:
                p.issues.append(f"{key}: cannot parse {raw!r}")
                num = None
            if num is not None:
                setattr(p, key, num * scale)
        params.append(p)
    return params
