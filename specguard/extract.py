"""Step 1 of the pipeline: PDF -> list of Parameter.

How it works:
1. pdfplumber finds tables on each page (from the drawn lines).
2. We find the header row(s) and map columns: Symbol, Min, Typ, Max, Unit
   (and Parameter / Conditions if they are inside the table).
3. Infineon puts the parameter name LEFT of the table and the test conditions
   RIGHT of it, outside the drawn lines. For those we crop the page at the
   row's height and read the text there.
4. One cell can hold several values for several test conditions
   ("0.5\\n10" at Tj=25 °C and Tj=125 °C). We split those into one Parameter each.

Anything we are not sure about goes into Parameter.issues; verify.py adds more.
"""
import re

import pdfplumber

from .models import Parameter
from .units import parse_number, parse_unit
from .verify import verify

HEADER_KEYWORDS = {
    "symbol": ("symbol",),
    "min": ("min",),
    "typ": ("typ",),
    "max": ("max",),
    "value": ("value",),
    "unit": ("unit",),
    "name": ("parameter", "characteristic", "thermal"),
    "conditions": ("condition", "note", "test"),
}
VALUE_KEYS = ("min", "typ", "max")


def _map_header(rows: list[list]) -> tuple[dict[str, int], int]:
    """Find which column holds what. Headers can span 2 rows
    ('Values' on row 1, 'Min. Typ. Max.' on row 2). Returns (columns, header_row_count).

    Accepted layouts:
    - Symbol + Min/Typ/Max (Infineon, ST) or Symbol + Value (absolute maximum ratings)
    - Parameter + Min/Typ/Max without a Symbol column (TI: symbol is inside the name cell)
    """
    cols: dict[str, int] = {}
    for depth, row in enumerate(rows[:3]):
        for i, cell in enumerate(row):
            text = (cell or "").strip().lower()
            for key, words in HEADER_KEYWORDS.items():
                # 'Values' (plural) is a group title above Min/Typ/Max, not a Value column
                match = text.rstrip(".") == "value" if key == "value" else text.startswith(words)
                if key not in cols and match:
                    cols[key] = i
        has_minmax = bool(cols.keys() & set(VALUE_KEYS))
        if "unit" in cols and (("symbol" in cols and (has_minmax or "value" in cols))
                               or ("name" in cols and has_minmax)):
            if has_minmax:
                cols.pop("value", None)  # 'Values' is just the group title above Min/Typ/Max
            return cols, depth + 1
    return {}, 0


def text_with_subscripts(chars: list[dict]) -> list[str]:
    """Rebuild lines like 'VGS=0 V' from PDF characters.

    The PDF stores subscripts ('GS' in V_GS) as smaller characters a few points
    lower, so normal text extraction puts them on their own line. We attach each
    small character to the closest normal-size line above it, then sort by x.
    """
    if not chars:
        return []
    big = max(c["size"] for c in chars)
    lines: list[list[dict]] = []
    for c in sorted((c for c in chars if c["size"] >= 0.9 * big), key=lambda c: c["top"]):
        if lines and abs(lines[-1][0]["top"] - c["top"]) < 2:
            lines[-1].append(c)
        else:
            lines.append([c])
    for c in (c for c in chars if c["size"] < 0.9 * big):
        above = [ln for ln in lines if ln[0]["top"] <= c["top"]]
        (above[-1] if above else lines[0]).append(c)
    out = []
    for ln in lines:
        ln.sort(key=lambda c: c["x0"])
        text = ln[0]["text"]
        for prev, c in zip(ln, ln[1:]):
            gap = c["x0"] - prev["x1"]
            text += (" " if gap > 0.2 * c["size"] else "") + c["text"]
        out.append(re.sub(r"\s+", " ", text).strip())
    return [t for t in out if t]


def _split(cell) -> list[str]:
    return [v.strip() for v in (cell or "").split("\n") if v.strip()]


def _cell_lines(page, table, row_idx, col) -> list[str]:
    """Text of one table cell, with subscripts merged back (V + GS -> VGS)."""
    bbox = table.rows[row_idx].cells[col]
    return text_with_subscripts(page.crop(bbox).chars) if bbox else []


def _range_value(text: str) -> tuple[str | None, str | None]:
    """Single 'Value' column of absolute maximum ratings: '±20' -> (-20, 20),
    '-55 to 175' -> (-55, 175), '100' -> (None, 100): the value is a maximum."""
    text = text.replace(" ", "")
    if text.startswith("\u00b1"):
        return "-" + text[1:], text[1:]
    if "to" in text:
        lo, hi = text.split("to", 1)
        return lo, hi
    return None, text or None


def _positional_values(page, table, row_idx, cols, n_header) -> dict[str, list[str]]:
    """TI draws no vertical lines, so pdfplumber merges Min/Typ/Max into one cell ('1.5 1.9 2.3').
    We read the numbers' x positions and give each one to the closest Min/Typ/Max header."""
    centers = {}
    for key in VALUE_KEYS:
        for d in range(n_header):
            if key in cols and (bbox := table.rows[d].cells[cols[key]]):
                centers[key] = (bbox[0] + bbox[2]) / 2
                break
    # The row bbox can span several visual rows when a neighbour cell is merged,
    # so take the height from the value cell itself.
    cells = table.rows[row_idx].cells
    row_bbox = next(cells[cols[k]] for k in VALUE_KEYS if k in cols and cells[cols[k]])
    x0 = min(centers.values()) - 30
    x1 = max(centers.values()) + 30
    out: dict[str, list[str]] = {k: [] for k in VALUE_KEYS}
    for w in page.crop((x0, row_bbox[1], x1, row_bbox[3])).extract_words():
        try:
            parse_number(w["text"])
        except ValueError:
            continue
        mid = (w["x0"] + w["x1"]) / 2
        out[min(centers, key=lambda k: abs(centers[k] - mid))].append(w["text"])
    return out


def extract(pdf_path: str, part: str) -> list[Parameter]:
    params: list[Parameter] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            for table in page.find_tables():
                rows = table.extract()
                cols, n_header = _map_header(rows)
                if not cols:
                    continue  # not a parameter table (e.g. ordering info)
                prev: dict = {}
                for row_idx in range(n_header, len(rows)):
                    params += _row_to_params(page, table, rows, row_idx, cols, n_header,
                                             part, page_no, prev)
    return [verify(p) for p in params]


def _row_to_params(page, table, rows, row_idx, cols, n_header, part, page_no, prev) -> list[Parameter]:
    """prev holds symbol/name/unit/conditions of the row above. A merged cell (pdfplumber
    returns None) means 'same as above', so those fields are carried down."""
    row = rows[row_idx]
    cell = lambda key: row[cols[key]] if key in cols else None
    value_keys = [k for k in (*VALUE_KEYS, "value") if k in cols]
    if all(not cell(k) for k in value_keys) and not cell("unit"):
        return []  # section title like 'STATIC CHARACTERISTICS', or empty row

    if "symbol" in cols:
        raw = cell("symbol")
        if raw is None:
            symbol, name = prev.get("symbol", ""), prev.get("name", "")
        else:
            # 'R\nDS(on)': the newline is a subscript. ' (1)' is a footnote mark.
            symbol = re.sub(r"\s+", "", re.sub(r"\s+(\(\d+\))+", "", raw))
            if "name" in cols:
                name = " ".join(_split(cell("name")))
            else:  # Infineon: name is printed left of the table
                top, bottom = table.rows[row_idx].bbox[1], table.rows[row_idx].bbox[3]
                name = " ".join((page.crop((0, top, table.bbox[0], bottom)).extract_text() or "").split())
    else:  # TI: 'BV Drain-to-source voltage' + subscript 'DSS' in one cell, left of the header
        col = next((j for j in range(cols["name"] + 1) if row[j]), None)
        if col is None:
            symbol, name = prev.get("symbol", ""), prev.get("name", "")
        else:
            first, _, name = " ".join(_cell_lines(page, table, row_idx, col)).partition(" ")
            symbol = first
    name = re.sub(r"\(\d+\)", "", name).strip()
    if not symbol:
        return []

    if "conditions" in cols:
        cond_lines = (prev.get("conditions", []) if cell("conditions") is None
                      else _cell_lines(page, table, row_idx, cols["conditions"]))
    else:  # Infineon: conditions are printed right of the table
        top, bottom = table.rows[row_idx].bbox[1], table.rows[row_idx].bbox[3]
        cond_lines = text_with_subscripts(page.crop((table.bbox[2], top, page.width, bottom)).chars)

    unit = (prev.get("unit", "") if cell("unit") is None else cell("unit")).strip()
    prev.update(symbol=symbol, name=name, unit=unit, conditions=cond_lines)

    if "value" in cols:
        lo, hi = _range_value(" ".join(_split(cell("value"))))
        values = {"min": [lo] if lo else [], "typ": [], "max": [hi] if hi else []}
    elif any(k in cols and cell(k) is None for k in VALUE_KEYS):
        # merged Min/Typ/Max cell: a lone '1' could be min, typ or max, so use its position
        values = _positional_values(page, table, row_idx, cols, n_header)
    else:
        values = {k: _split(cell(k)) for k in VALUE_KEYS}
    n = max(1, *(len(v) for v in values.values()))
    parsed_unit = parse_unit(unit)
    scale = parsed_unit[1] if parsed_unit else 1.0

    out = []
    for k in range(n):
        p = Parameter(part=part, page=page_no, symbol=symbol, unit=unit,
                      base_unit=parsed_unit[0] if parsed_unit else None, name=name)
        for key, vals in values.items():
            if len(vals) == n:
                raw = vals[k]
            elif len(vals) <= 1:
                raw = vals[0] if vals else None  # one value shared by all conditions
            else:
                p.issues.append(f"{key}: {len(vals)} values for {n} conditions")
                raw = None
            try:
                num = parse_number(raw)
            except ValueError:
                p.issues.append(f"{key}: cannot parse {raw!r}")
                num = None
            setattr(p, key, None if num is None else num * scale)
        if len(cond_lines) == n:
            p.conditions = cond_lines[k]
        else:
            p.conditions = " ".join(cond_lines)
            if n > 1:
                p.issues.append(f"{n} values but {len(cond_lines)} condition lines: pairing unsure")
        p.conditions = re.sub(r"\s*\(see [^)]*\)", "", p.conditions).strip()
        out.append(p)
    return out
