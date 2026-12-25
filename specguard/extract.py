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
from dataclasses import replace

import pdfplumber

from .models import Parameter
from .units import PREFIXES, clean_text, parse_number, parse_unit
from .text_tables import extract_text_table
from .verify import verify

HEADER_KEYWORDS = {
    "symbol": ("symbol", "sym"),  # Microchip: 'Sym'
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
                match = (text.rstrip(".") in ("value", "rating", "limit") if key == "value"
                         else text.startswith(words))
                if key not in cols and match:
                    cols[key] = i
        has_minmax = bool(cols.keys() & set(VALUE_KEYS))
        if "unit" in cols and (("symbol" in cols and (has_minmax or "value" in cols))
                               or ("name" in cols and has_minmax)):
            if has_minmax:
                cols.pop("value", None)  # 'Values' is just the group title above Min/Typ/Max
            return cols, depth + 1
    return {}, 0


def _align_to_data(table, cols: dict[str, int], n_header: int) -> dict[str, int]:
    """ST draws header cells and data cells on different grids: 'Symbol' sits in grid
    column 1 while the symbols sit in a wider cell starting at column 0. Map each header
    to the data column whose cell lies under the header's x centre."""
    if any(r.cells[col] for col in cols.values() for r in table.rows[n_header:]):
        return cols  # some header column holds data: the grids agree (TI merges only Min/Typ/Max)
    out = {}
    for key, col in cols.items():
        hdr = next((r.cells[col] for r in table.rows[:n_header] if r.cells[col]), None)
        out[key] = col
        if hdr is None:
            continue
        x = (hdr[0] + hdr[2]) / 2
        for r in table.rows[n_header:]:
            j = next((j for j, b in enumerate(r.cells) if b and b[0] <= x <= b[2]), None)
            if j is not None:
                out[key] = j
                break
    return out


def _header_centres(table, cols: dict[str, int], n_header: int) -> dict[str, float]:
    out = {}
    for key, col in cols.items():
        # lowest header row first: 'Min.' sits under a merged 'Values' cell that spans all three
        hdr = next((r.cells[col] for r in reversed(table.rows[:n_header]) if r.cells[col]), None)
        if hdr:
            out[key] = (hdr[0] + hdr[2]) / 2
    return out


def _cols_by_x(table, centres: dict[str, float]) -> dict[str, int]:
    """Column index under each header x centre, read from the first row of `table`."""
    cells = table.rows[0].cells
    out = {}
    for key, x in centres.items():
        j = next((j for j, b in enumerate(cells) if b and b[0] <= x <= b[2]), None)
        if j is not None and j not in out.values():
            out[key] = j
    return out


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
        out.append(re.sub(r"\s+", " ", clean_text(text)).strip())
    return [t for t in out if t]


def _split(cell) -> list[str]:
    return [v.strip() for v in (cell or "").split("\n") if v.strip()]


def _chars_in(page, bbox) -> list[dict]:
    """Characters whose CENTRE lies in bbox. page.crop() also keeps characters that only
    touch the box, which pulled neighbour-row text into IR cells ('Qgd' became 'Qggds')."""
    x0, top, x1, bottom = bbox
    return [c for c in page.chars
            if x0 <= (c["x0"] + c["x1"]) / 2 <= x1 and top <= (c["top"] + c["bottom"]) / 2 <= bottom]


def _cell_lines(page, table, row_idx, col) -> list[str]:
    """Text of one table cell, with subscripts merged back (V + GS -> VGS)."""
    bbox = table.rows[row_idx].cells[col]
    return text_with_subscripts(_chars_in(page, bbox)) if bbox else []


def _split_symbol_name(chars: list[dict]) -> tuple[str, str]:
    """TI puts the symbol anywhere inside the name cell: 'Minimum operating V_OFF voltage
    after supply start'. Taking the first word gives 'Minimum'. The reliable signal is
    the font: the symbol is the run of normal-size letters directly followed by smaller
    subscript letters ('V' + 'OFF')."""
    if not chars:
        return "", ""
    big = max(c["size"] for c in chars)
    chars = _drop_footnote_marks(chars, big)
    small = [c for c in chars if c["size"] < 0.9 * big]
    if not small:  # no subscript at all: fall back to 'first word is the symbol'
        return _first_word_symbol(chars)
    s0 = min(small, key=lambda c: (c["top"], c["x0"]))
    sub = [s0]
    for c in sorted((c for c in small if abs(c["top"] - s0["top"]) < 2 and c["x0"] > s0["x0"]),
                    key=lambda c: c["x0"]):
        if c["x0"] - sub[-1]["x1"] < 0.3 * c["size"]:
            sub.append(c)
    base: list[dict] = []
    line = [c for c in chars if c["size"] >= 0.9 * big and 0 <= s0["top"] - c["top"] < big]
    edge = s0["x0"]
    for c in sorted((c for c in line if c["x1"] <= s0["x0"] + 1), key=lambda c: -c["x1"]):
        if edge - c["x1"] > 0.2 * c["size"] or not c["text"].strip():
            break
        base.insert(0, c)
        edge = c["x0"]
    if not base:
        return _first_word_symbol(chars)
    used = {id(c) for c in base + sub}
    symbol = "".join(c["text"] for c in base + sub)
    rest = [c for c in chars if id(c) not in used]
    name = " ".join(text_with_subscripts(rest))
    if re.fullmatch(r"[A-Z0-9_]{1,2}", name):  # symbol wrapped onto a 2nd line: 'IQ_ACTIV' + 'E'
        symbol, name = symbol + name, ""
    if re.match(r"^[-\u2013]\s", name):  # 'VDD – VOH': the symbol is an expression
        dash = min((c for c in rest if c["text"] in "-\u2013"), key=lambda c: (c["top"], c["x0"]))
        symbol2, name = _split_symbol_name([c for c in rest if c is not dash])
        symbol, name = f"{symbol}-{symbol2}", re.sub(r"^[-\u2013]\s*", "", name)
    return symbol, name


def _first_word_symbol(chars: list[dict]) -> tuple[str, str]:
    """'gfs Transconductance' -> ('gfs', 'Transconductance'). But 'Programming time' has no
    symbol: a capitalised word ('Programming') or a long lowercase word is a name, not a symbol."""
    text = " ".join(text_with_subscripts(chars))
    first, _, rest = text.partition(" ")
    if re.fullmatch(r"[A-Z][a-z]{2,}.*|[a-z]{5,}", first):  # 'Low', 'Pin', 'Programming' are words
        return "", text
    return first, rest


def _drop_footnote_marks(chars: list[dict], big: float) -> list[dict]:
    """Footnote marks like '(1)' are printed small, like subscripts. Remove runs of small
    characters that read '(digits)' so they are not taken for a symbol's subscript."""
    small = sorted((c for c in chars if c["size"] < 0.9 * big), key=lambda c: (round(c["top"]), c["x0"]))
    runs: list[list[dict]] = []
    for c in small:
        if runs and abs(runs[-1][-1]["top"] - c["top"]) < 2 and c["x0"] - runs[-1][-1]["x1"] < 1:
            runs[-1].append(c)
        else:
            runs.append([c])
    drop = {id(c) for r in runs if re.fullmatch(r"\(\d+\)", "".join(c["text"] for c in r)) for c in r}
    return [c for c in chars if id(c) not in drop]


def _covering_bbox(table, x: float, y: float):
    """The table cell (merged or not) that covers point (x, y) of the grid."""
    return next((b for b in table.cells if b[0] <= x <= b[2] and b[1] <= y <= b[3]), None)


def _condition_lines(page, table, row_idx, cols) -> list[str]:
    """TI spreads test conditions over two columns, and one condition cell can be merged
    sideways or downwards. For each conditions column, find the real cell covering this
    row and read its text. A downward-merged cell is then shared by every row it covers."""
    value_cols = [cols[k] for k in (*VALUE_KEYS, "value") if k in cols]
    lo, hi = max(cols.get("symbol", -1), cols.get("name", -1)), min(value_cols)
    cond_cols = list(range(lo + 1, hi)) if lo < cols["conditions"] < hi else [cols["conditions"]]
    cells = [c for c in table.rows[row_idx].cells if c]
    y = min(cells, key=lambda b: b[3] - b[1])
    y = (y[1] + y[3]) / 2  # centre of this row's smallest cell (merged cells are taller)
    seen, lines = [], []
    for col in cond_cols:
        xs = [r.cells[col] for r in table.rows if r.cells[col]]
        if not xs:
            continue
        bbox = _covering_bbox(table, (xs[0][0] + xs[0][2]) / 2, y)
        if bbox and bbox not in seen:
            seen.append(bbox)
            lines += [re.sub(r"\[\d+\]", "", t).strip() for t in text_with_subscripts(_chars_in(page, bbox))]
    return [t for t in lines if t]


def _merged_from_above(table, row_idx: int, col: int) -> bool:
    """True if this row's cell in `col` is covered by a cell that starts in a row above.
    pdfplumber returns None both for that and for a cell it could not see, so the
    geometry decides. Without this, a row with no printed symbol (TI 'Peak pullup
    current') took the symbol of the row above."""
    xs = [r.cells[col] for r in table.rows if r.cells[col]]
    cells = [c for c in table.rows[row_idx].cells if c]
    if not xs or not cells:
        return False
    top = min(c[1] for c in cells)
    y = (top + min(c[3] for c in cells)) / 2
    bbox = _covering_bbox(table, (xs[0][0] + xs[0][2]) / 2, y)
    return bool(bbox) and bbox[1] < top - 1


def _strip_footnote(raw: str | None) -> str | None:
    """Footnote marks glued to a value: Infineon '151)' = 15 + footnote 1, Vishay '12.6 b, c'."""
    if not raw:
        return raw
    return re.sub(r"\s*\d\)$|\s+[a-z](\s*,\s*[a-z])*$", "", raw) or None


def unit_text(row, cols) -> str:
    return (row[cols["unit"]] or "") if "unit" in cols else ""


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
            parse_number(w["text"].lstrip("\u00b1"))
        except ValueError:
            continue
        mid = (w["x0"] + w["x1"]) / 2
        out[min(centers, key=lambda k: abs(centers[k] - mid))].append(w["text"])
    return out


def extract(pdf_path: str, part: str) -> list[Parameter]:
    params: list[Parameter] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            before = len(params)
            last = None  # (cols, column count, header x centres) of the last parameter table
            for table in page.find_tables():
                rows = [[clean_text(c) for c in r] for r in table.extract()]
                cols, n_header = _map_header(rows)
                cont_issues: list[str] = []
                if not cols and last and rows:
                    # table continued without its header row. Same column count (IR): reuse the
                    # header's columns. Different count (onsemi: one small table per row): match
                    # columns to the header by x position.
                    same = len(rows[0]) == last[1]
                    cols, n_header = (dict(last[0]) if same else _cols_by_x(table, last[2])), 0
                    if any(k in last[0] and k not in cols for k in VALUE_KEYS):
                        # Min/Typ/Max collapsed into fewer columns: the match is not trustworthy
                        cont_issues = ["columns matched to an earlier header by position; unsure"]
                    if not ({"symbol", "unit"} <= cols.keys() or {"name", "unit"} <= cols.keys()):
                        continue
                if not cols:
                    continue  # not a parameter table (e.g. ordering info)
                cols = _align_to_data(table, cols, n_header)
                groups = sum(1 for r in rows[:n_header] for c in r if (c or "").strip().lower().startswith("min"))
                table_issues = ["table has several Min/Max column groups"] if groups > 1 else []
                table_issues += cont_issues
                if "unit" in cols and any(
                        line.strip() in PREFIXES for r in rows[n_header:] for line in (r[cols["unit"]] or "").split("\n")[:-1]):
                    # Hall switch: the 'µ' of 'µA' is drawn inside the next row's cell, so no unit in
                    # this table can be tied to its row with certainty
                    table_issues.append("unit prefix printed apart from its unit in this table")
                if n_header:
                    last = (cols, len(rows[0]), _header_centres(table, cols, n_header))
                prev: dict = {}
                for row_idx in range(n_header, len(rows)):
                    params += _row_to_params(page, table, rows, row_idx, cols, n_header,
                                             part, page_no, prev, table_issues)
            if len(params) == before:  # no table with lines found anything: try text positions
                params += extract_text_table(page, part, page_no)
    return [verify(p) for p in params]


def _row_to_params(page, table, rows, row_idx, cols, n_header, part, page_no, prev,
                   table_issues=()) -> list[Parameter]:
    """prev holds symbol/name/unit/conditions of the row above. A merged cell (pdfplumber
    returns None) means 'same as above', so those fields are carried down."""
    row = rows[row_idx]
    cell = lambda key: row[cols[key]] if key in cols else None
    value_keys = [k for k in (*VALUE_KEYS, "value") if k in cols]
    row_issues: list[str] = list(table_issues)
    extra_cond = ""
    extra_symbols: list[str] = []
    carried_values = None
    if all(not cell(k) for k in value_keys) and not cell("unit"):
        # ST: 'Tstg' shares one merged value cell with 'TJ' above it (cells are None).
        # A section title like 'STATIC CHARACTERISTICS' has no name cell, so it is skipped.
        if (all(cell(k) is None for k in value_keys) and "values" in prev
                and sum(1 for c in row if c) >= 2):  # a section title fills one cell only
            carried_values = prev["values"]
            if "symbol" in cols and cell("symbol") is None:
                # symbol AND values merged with the row above: we cannot tell which symbol it is
                row_issues.append("symbol and values shared with the row above")
        else:
            return []

    if "symbol" in cols:
        raw = cell("symbol")
        if raw is None:
            symbol, name = prev.get("symbol", ""), prev.get("name", "")
            if not _merged_from_above(table, row_idx, cols["symbol"]):
                row_issues.append("no symbol printed; symbol of the row above used")
        else:
            # 'R\nDS(on)': the newline is a subscript. ' (1)' is a footnote mark.
            symbol = re.sub(r"\s+", "", re.sub(r"\s+(\(\d+\))+", "", raw))
            if "\n" in raw and "@" not in raw and raw.count("\n") < 3:
                # rebuild from positions: 'ΔV /T' + subscripts 'DS', 'J' -> 'ΔVDS/TJ'
                pos = " ".join(_cell_lines(page, table, row_idx, cols["symbol"]))
                pos = re.sub(r"\s+", "", re.sub(r"\s+(\(\d+\))+", "", pos))
                if pos:
                    symbol = pos
            if "@" in raw:  # IR style: 'ID @ TC = 25°C' puts a condition in the symbol cell
                sym, _, extra_cond = " ".join(_cell_lines(page, table, row_idx, cols["symbol"])).partition("@")
                symbol = re.sub(r"\s+", "", sym)
            lines = raw.split("\n")
            if len(lines) >= 4 and len(lines) % 2 == 0 and all(len(x.strip()) <= 2 for x in lines[::2]):
                # IR: 'T\nJ\nT\nSTG' = letter, subscript, letter, subscript: TJ and TSTG share the row
                extra_symbols = [lines[i].strip() + lines[i + 1].strip() for i in range(2, len(lines), 2)]
                symbol = lines[0].strip() + lines[1].strip()
            elif raw.count("\n") >= 3:
                row_issues.append("symbol cell holds several symbols")
            if "name" in cols:
                name = " ".join(_split(cell("name")))
            else:  # Infineon: name is printed left of the table
                top, bottom = table.rows[row_idx].bbox[1], table.rows[row_idx].bbox[3]
                name = " ".join(text_with_subscripts(_chars_in(page, (0, top, table.bbox[0], bottom))))
    else:  # no 'Symbol' header: TI or IR style
        name_cell = row[cols["name"]]
        sym_col = next((j for j in range(cols["name"]) if row[j]), None)
        if sym_col is not None and name_cell:  # IR: own symbol cell, header left blank
            symbol = re.sub(r"\s+", "", " ".join(_cell_lines(page, table, row_idx, sym_col)))
            name = " ".join(_split(name_cell))
        elif sym_col is not None or name_cell:  # TI: 'BV Drain-to-source voltage' + subscript 'DSS'
            col = sym_col if sym_col is not None else cols["name"]
            if sym_col is None and cols["name"] > 0 and row[0] is None:
                # IR: merged symbol cell, so same symbol as the row above, new name
                symbol, name = prev.get("symbol", ""), " ".join(_split(name_cell))
                if not _merged_from_above(table, row_idx, 0):
                    row_issues.append("no symbol printed; symbol of the row above used")
            else:
                symbol, name = _split_symbol_name(_chars_in(page, table.rows[row_idx].cells[col]))
        else:
            symbol, name = prev.get("symbol", ""), prev.get("name", "")
            if not _merged_from_above(table, row_idx, 0):
                row_issues.append("no symbol printed; symbol of the row above used")
    symbol = re.sub(r"\s+", "", symbol)
    m = re.fullmatch(r"([A-Z][A-Za-z]*),([A-Z][A-Za-z]*)", symbol)
    if m and m.group(1)[0] == m.group(2)[0]:
        # 'TJ, Tstg': two symbols of the same kind share one row. 'VESD,HBM' is one symbol with a
        # subscript, and a lowercase part ('ID,pulse') is a subscript too.
        symbol, extra_symbols = m.group(1), [m.group(2), *extra_symbols]
    if "(cid:" in symbol + unit_text(row, cols):
        # pdfplumber writes '(cid:N)' for a glyph the font does not map to Unicode
        # (onsemi: θ, Ψ, µ, Ω). Its meaning cannot be known from the text.
        row_issues.append("unreadable glyph (cid) in symbol or unit")
    name = re.sub(r"\(\d+\)|\s*\d\)", "", name).strip()  # footnotes '(1)' and '1)'

    if not symbol:
        return []

    if "conditions" in cols:
        cond_lines = _condition_lines(page, table, row_idx, cols)
    else:  # Infineon: conditions are printed right of the table
        top, bottom = table.rows[row_idx].bbox[1], table.rows[row_idx].bbox[3]
        cond_lines = text_with_subscripts(_chars_in(page, (table.bbox[2], top, page.width, bottom)))

    if extra_cond.strip():
        cond_lines = [extra_cond.strip(), *cond_lines] if len(cond_lines) <= 1 else cond_lines
        cond_lines = [", ".join(cond_lines)] if len(cond_lines) > 1 else cond_lines
    if cell("unit") is None:
        unit = prev.get("unit", "")
    else:  # from character centres: crop-based text let 'µ' of 'µA' slip into the next row
        unit = "".join(_cell_lines(page, table, row_idx, cols["unit"])).replace(" ", "") or cell("unit").strip()
    prev.update(symbol=symbol, name=name, unit=unit, conditions=cond_lines)

    if carried_values is not None:
        values = carried_values
    elif "value" in cols:
        lo, hi = _range_value(" ".join(_strip_footnote(v) or "" for v in _split(cell("value"))))
        values = {"min": [lo] if lo else [], "typ": [], "max": [hi] if hi else []}
    elif any(k in cols and cell(k) is None for k in VALUE_KEYS):
        # merged Min/Typ/Max cell: a lone '1' could be min, typ or max, so use its position
        values = _positional_values(page, table, row_idx, cols, n_header)
    else:
        values = {k: _split(cell(k)) for k in VALUE_KEYS}
    if len(values["typ"]) == 1 and values["typ"][0].startswith("\u00b1"):
        values["typ"] = [values["typ"][0][1:]]  # TI peak current 'typ ±4 A': store the magnitude
    for key in ("min", "max"):  # IR style: '± 30' or '-55 to + 175' inside a Max column
        if len(values[key]) == 1 and re.search(r"\u00b1|\dto", values[key][0].replace(" ", "")):
            lo, hi = _range_value(values[key][0])
            values["min"], values["max"] = [lo] if lo else [], [hi] if hi else []
            break
    raw_values = " ".join(cell(k) or "" for k in value_keys)
    if re.search(r"[*\u00d7]|V\s*\+|VCC|VDD", raw_values):
        row_issues.append("limit is an expression (e.g. 0.7 * V+), not a number")
    prev["values"] = values
    n = max(1, *(len(v) for v in values.values()))
    parsed_unit = parse_unit(unit)
    scale = parsed_unit[1] if parsed_unit else 1.0

    out = []
    for k in range(n):
        p = Parameter(part=part, page=page_no, symbol=symbol, unit=unit,
                      base_unit=parsed_unit[0] if parsed_unit else None, name=name,
                      issues=list(row_issues))
        for key, vals in values.items():
            if len(vals) == n:
                raw = vals[k]
            elif len(vals) <= 1:
                raw = vals[0] if vals else None  # one value shared by all conditions
            else:
                p.issues.append(f"{key}: {len(vals)} values for {n} conditions")
                raw = None
            raw = _strip_footnote(raw)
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
        if p.conditions in ("-", "\u2013"):  # a dash in the conditions column means 'none'
            p.conditions = ""
        out.append(p)
    # one row, several symbols with the same limits (IR: TJ and TSTG)
    out += [replace(p, symbol=sym, issues=list(p.issues)) for sym in extra_symbols for p in list(out)]
    return out
