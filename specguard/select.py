"""Step 5: part selection. "Which parts have V(BR)DSS >= 40 V and RDS(on) <= 3 mΩ?"

Worst-case rule, because a design must work for every chip, not the average one:
  'X >= v' uses the guaranteed MIN of X
  'X <= v' uses the guaranteed MAX of X
Typical values are never used. A part with no guaranteed value does not qualify.
If X has several rows (e.g. RDS(on) at VGS=4.5 V and at 10 V), one passing row is
enough, and the report shows which conditions it was measured under.
"""
import re
import sqlite3

from .units import parse_number, parse_unit

# Same quantity, different names by manufacturer (TI writes BVDSS, Nexperia RDSon).
SYMBOL_ALIASES = {"V(BR)DSS": ["V(BR)DSS", "BVDSS"], "RDS(on)": ["RDS(on)", "RDSon"]}


def parse_constraint(text: str) -> tuple[str, str, float, str | None]:
    """'RDS(on)<=3mΩ' -> ('RDS(on)', '<=', 0.003, 'Ω')."""
    m = re.fullmatch(r"\s*(.+?)\s*(>=|<=)\s*([-\d.]+)\s*(\S*)\s*", text)
    if not m:
        raise ValueError(f"bad constraint {text!r}, expected e.g. 'RDS(on)<=3mΩ'")
    symbol, op, number, unit = m.groups()
    base_unit, scale = None, 1.0
    if unit:
        parsed = parse_unit(unit)
        if parsed is None:
            raise ValueError(f"unknown unit {unit!r}")
        base_unit, scale = parsed
    return symbol, op, parse_number(number) * scale, base_unit


def select(con: sqlite3.Connection, constraints: list[str]) -> list[dict]:
    """Returns one dict per qualifying part: {"part", "matches": {constraint: row}}."""
    result: dict[str, dict] | None = None
    for text in constraints:
        symbol, op, limit, base_unit = parse_constraint(text)
        names = SYMBOL_ALIASES.get(symbol, [symbol])
        column = "min" if op == ">=" else "max"
        rows = con.execute(
            f"SELECT * FROM parameters WHERE symbol IN ({','.join('?' * len(names))})"
            f" AND {column} IS NOT NULL ORDER BY {column} {'DESC' if op == '>=' else 'ASC'}",
            names,
        ).fetchall()
        passing: dict[str, dict] = {}
        for r in rows:
            if base_unit and r["base_unit"] != base_unit:
                continue
            if (r[column] >= limit) if op == ">=" else (r[column] <= limit):
                passing.setdefault(r["part"], {text: r})  # rows are sorted best first
        if result is None:
            result = passing
        else:
            result = {p: {**m, **passing[p]} for p, m in result.items() if p in passing}
    return [{"part": p, "matches": m} for p, m in sorted((result or {}).items())]
