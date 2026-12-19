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
    "unit": ("unit",),
    "name": ("parameter", "characteristic"),
    "conditions": ("condition", "note"),
}


def _map_header(rows: list[list]) -> tuple[dict[str, int], int]:
    """Find which column holds what. Headers can span 2 rows
    ('Values' on row 1, 'Min. Typ. Max.' on row 2). Returns (columns, header_row_count)."""
    cols: dict[str, int] = {}
    for depth, row in enumerate(rows[:3]):
        for i, cell in enumerate(row):
            text = (cell or "").strip().lower()
            for key, words in HEADER_KEYWORDS.items():
                if key not in cols and any(text.startswith(w) for w in words):
                    cols[key] = i
        if {"symbol", "unit"} <= cols.keys() and cols.keys() & {"min", "typ", "max"}:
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


def extract(pdf_path: str, part: str) -> list[Parameter]:
    params: list[Parameter] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            for table in page.find_tables():
                rows = table.extract()
                cols, n_header = _map_header(rows)
                if not cols:
                    continue  # not a parameter table (e.g. ordering info)
                for row_idx in range(n_header, len(rows)):
                    params += _row_to_params(page, table, rows, row_idx, cols, part, page_no)
    return [verify(p) for p in params]


def _row_to_params(page, table, rows, row_idx, cols, part, page_no) -> list[Parameter]:
    row = rows[row_idx]
    cell = lambda key: row[cols[key]] if key in cols else None
    # Symbol cells look like 'R\nDS(on)': the newline is a subscript, not a 2nd value.
    symbol = re.sub(r"\s+", "", cell("symbol") or "")
    if not symbol:
        return []

    top, bottom = table.rows[row_idx].bbox[1], table.rows[row_idx].bbox[3]
    if "name" in cols:
        name = " ".join(_split(cell("name")))
    else:
        name = " ".join((page.crop((0, top, table.bbox[0], bottom)).extract_text() or "").split())
    if "conditions" in cols:
        cond_lines = _split(cell("conditions"))
    else:
        right = page.crop((table.bbox[2], top, page.width, bottom))
        cond_lines = text_with_subscripts(right.chars)

    values = {k: _split(cell(k)) for k in ("min", "typ", "max")}
    n = max(1, *(len(v) for v in values.values()))
    unit = (cell("unit") or "").strip()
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
            p.conditions = "; ".join(cond_lines)
            if n > 1:
                p.issues.append(f"{n} values but {len(cond_lines)} condition lines: pairing unsure")
        out.append(p)
    return out
