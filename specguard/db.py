"""Step 3: store parameters in SQLite.

Re-importing the same datasheet replaces its rows instead of adding duplicates
(delete + insert inside one transaction), so the import is idempotent.
"""
import json
import sqlite3

from .models import Parameter

SCHEMA = """
CREATE TABLE IF NOT EXISTS parameters (
    id          INTEGER PRIMARY KEY,
    part        TEXT NOT NULL,
    page        INTEGER NOT NULL,
    name        TEXT,
    symbol      TEXT NOT NULL,
    min         REAL,          -- SI base unit
    typ         REAL,
    max         REAL,
    unit        TEXT,          -- as printed, e.g. 'mΩ'
    base_unit   TEXT,          -- e.g. 'Ω'
    conditions  TEXT,
    status      TEXT NOT NULL, -- 'verified' | 'needs_review'
    issues      TEXT           -- JSON list
);
CREATE INDEX IF NOT EXISTS idx_symbol ON parameters(symbol);
CREATE INDEX IF NOT EXISTS idx_part ON parameters(part);
"""


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def save(con: sqlite3.Connection, part: str, params: list[Parameter]) -> None:
    with con:  # one transaction: either the whole datasheet is stored or nothing
        con.execute("DELETE FROM parameters WHERE part = ?", (part,))
        con.executemany(
            "INSERT INTO parameters (part, page, name, symbol, min, typ, max, unit,"
            " base_unit, conditions, status, issues) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(p.part, p.page, p.name, p.symbol, p.min, p.typ, p.max, p.unit, p.base_unit,
              p.conditions, p.status, json.dumps(p.issues)) for p in params],
        )


def find(con: sqlite3.Connection, symbol: str, part: str | None = None) -> list[sqlite3.Row]:
    sql, args = "SELECT * FROM parameters WHERE symbol = ?", [symbol]
    if part:
        sql += " AND part = ?"
        args.append(part)
    return con.execute(sql + " ORDER BY part, id", args).fetchall()
