"""Step 4: check measured / simulated values against datasheet limits.

Input CSV columns: part,symbol,value,unit[,conditions]
Each row gets one result:
  PASS / FAIL       value inside / outside [min, max]
  PASS_UNVERIFIED   inside the limits, but the limit itself is marked needs_review
  NO_SPEC           the part/symbol is not in the database
  AMBIGUOUS         several limits match (different test conditions); add a 'conditions' column
  UNIT_MISMATCH     e.g. a value in V checked against a limit in A
"""
import csv
import sqlite3
from dataclasses import dataclass

from .db import find
from .units import parse_number, parse_unit


@dataclass
class Result:
    part: str
    symbol: str
    value: str
    verdict: str
    detail: str = ""


def _fmt(row) -> str:
    lo = "-inf" if row["min"] is None else f"{row['min']:.4g}"
    hi = "+inf" if row["max"] is None else f"{row['max']:.4g}"
    return f"[{lo}, {hi}] {row['base_unit']} @ {row['conditions'] or 'no conditions'} (page {row['page']})"


def check_row(con: sqlite3.Connection, part: str, symbol: str, value: str, unit: str,
              conditions: str = "") -> Result:
    res = Result(part, symbol, f"{value} {unit}", "")
    specs = [s for s in find(con, symbol, part) if s["min"] is not None or s["max"] is not None]
    if conditions:
        specs = [s for s in specs if conditions.replace(" ", "") in (s["conditions"] or "").replace(" ", "")]
    if not specs:
        res.verdict = "NO_SPEC"
        return res
    if len(specs) > 1:
        res.verdict, res.detail = "AMBIGUOUS", " OR ".join(_fmt(s) for s in specs)
        return res
    spec = specs[0]
    parsed = parse_unit(unit)
    if parsed is None or parsed[0] != spec["base_unit"]:
        res.verdict, res.detail = "UNIT_MISMATCH", f"limit is in {spec['base_unit']}"
        return res
    v = parse_number(value) * parsed[1]
    ok = (spec["min"] is None or v >= spec["min"]) and (spec["max"] is None or v <= spec["max"])
    if not ok:
        res.verdict = "FAIL"
    else:
        res.verdict = "PASS" if spec["status"] == "verified" else "PASS_UNVERIFIED"
    res.detail = _fmt(spec)
    return res


def check_csv(con: sqlite3.Connection, csv_path: str) -> list[Result]:
    with open(csv_path, newline="", encoding="utf-8") as f:
        return [check_row(con, r["part"], r["symbol"], r["value"], r["unit"], r.get("conditions") or "")
                for r in csv.DictReader(f)]


def report_markdown(results: list[Result]) -> str:
    lines = ["| Part | Symbol | Value | Result | Limit |", "|---|---|---|---|---|"]
    lines += [f"| {r.part} | {r.symbol} | {r.value} | **{r.verdict}** | {r.detail} |" for r in results]
    fails = sum(r.verdict != "PASS" for r in results)
    lines.append(f"\n{len(results)} checks, {len(results) - fails} PASS, {fails} need attention.")
    return "\n".join(lines)
