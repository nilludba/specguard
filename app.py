"""SpecGuard GUI. Run: streamlit run app.py

Same functions as the CLI, nothing new in here: the GUI is only a front end.
"""
import os
import sqlite3
import tempfile

import streamlit as st

from specguard import db
from specguard.check import check_row
from specguard.extract import extract
from specguard.select import select

st.set_page_config(page_title="SpecGuard", layout="wide")
st.title("SpecGuard")
st.caption("Datasheet limits → verified database → automatic checks")

db_path = st.sidebar.text_input("Database file", "specguard.db")
con = db.connect(db_path)
parts = [r[0] for r in con.execute("SELECT DISTINCT part FROM parameters ORDER BY part")]
st.sidebar.write(f"{len(parts)} part(s) in database")

imp, browse, check, pick = st.tabs(["Import datasheet", "Browse", "Check values", "Select parts"])


def rows_to_table(rows: list[sqlite3.Row]) -> list[dict]:
    return [{k: r[k] for k in ("part", "page", "symbol", "name", "min", "typ", "max",
                               "base_unit", "conditions", "status")} for r in rows]


with imp:
    pdf = st.file_uploader("Datasheet PDF", type="pdf")
    part = st.text_input("Part number", placeholder="BSC014N06NS")
    if st.button("Extract", disabled=not (pdf and part)):
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(pdf.getvalue())
        try:
            params = extract(f.name, part)
        finally:
            os.unlink(f.name)
        db.save(con, part, params)
        review = [p for p in params if p.issues]
        st.success(f"{len(params)} parameters stored, {len(review)} need review")
        for p in review:
            st.warning(f"page {p.page}, {p.symbol}: {'; '.join(p.issues)}")

with browse:
    sym = st.text_input("Symbol (empty = all)", placeholder="RDS(on)")
    part_filter = st.selectbox("Part", ["all", *parts])
    sql, args = "SELECT * FROM parameters WHERE 1=1", []
    if sym:
        sql, args = sql + " AND symbol = ?", [*args, sym]
    if part_filter != "all":
        sql, args = sql + " AND part = ?", [*args, part_filter]
    st.dataframe(rows_to_table(con.execute(sql + " ORDER BY part, id", args).fetchall()),
                 width="stretch")

with check:
    st.write("One value per line: `part, symbol, value, unit, conditions (optional)`")
    text = st.text_area("Measured values", "BSC014N06NS, RDS(on), 1.38, mΩ, VGS=10 V")
    if st.button("Check"):
        results = []
        for line in filter(None, (ln.strip() for ln in text.splitlines())):
            f = [x.strip() for x in line.split(",", 4)]
            if len(f) < 4:
                st.error(f"Need at least 4 fields: {line}")
                continue
            r = check_row(con, f[0], f[1], f[2], f[3], f[4] if len(f) > 4 else "")
            results.append({"part": r.part, "symbol": r.symbol, "value": r.value,
                            "result": r.verdict, "limit": r.detail})
        st.dataframe(results, width="stretch")

with pick:
    st.write("Worst case: `>=` uses the guaranteed min, `<=` the guaranteed max.")
    text = st.text_area("Constraints, one per line", "V(BR)DSS>=40V\nRDS(on)<=3mΩ")
    if st.button("Find parts"):
        try:
            found = select(con, [c for c in text.splitlines() if c.strip()])
        except ValueError as e:
            st.error(str(e))
        else:
            st.write(f"**{len(found)}** part(s) meet all constraints")
            for f in found:
                st.subheader(f["part"])
                st.dataframe([{"constraint": c, "min": r["min"], "max": r["max"], "unit": r["base_unit"],
                               "conditions": r["conditions"], "page": r["page"], "status": r["status"]}
                              for c, r in f["matches"].items()], width="stretch")
