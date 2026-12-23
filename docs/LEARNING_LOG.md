# Development log

## 2026-12-19 – Day 1: working pipeline

**Built:** extract → verify → SQLite → check, CLI, benchmark scoring, tests.

**Why this order:** first make the whole pipeline work end to end on one real
datasheet, then improve each step. A perfect extractor with no way to check
results would prove nothing.

**Results:** on page 5 of Infineon BSC014N06NS, 19 of 19 hand-labeled values
extracted correctly, 0 wrong values marked as verified. Honest limit: one page,
one manufacturer, clean tables. Not yet proof that it generalizes.

**Surprises from the real PDF** (see ARCHITECTURE.md §4): subscripts on their own
line, two values in one cell, one dash character used for both "empty" and "minus",
names and conditions drawn outside the table.

**One remaining error:** on page 3 the symbol `Tj, Tstg` is read as `T,Tjstg`,
because the PDF stores the subscripts in a different order. The verify step catches
it and marks it `needs_review`, which is the intended behaviour.

**Next:**
1. Label one TI and one ST MOSFET datasheet (different table layout) and add them
   to the benchmark. Expect recall to drop: that is the useful result.
2. Fix what breaks.
3. Add the LLM fallback only for tables the rules cannot read.

## 2026-12-19 – Day 1, evening: three manufacturers

**Tested on ST STL110N10F7 and TI CSD18540Q5B.** Gold values for these came from
sources independent of my parser (TI's HTML datasheet, a separate PDF converter),
so the parser is not graded against itself.

**What broke:**
- TI: **0** parameters. No Symbol column, symbol and name in one cell, and no
  vertical lines, so Min/Typ/Max merge into one cell.
- ST: merged cells for unit/conditions, footnote marks in symbols, missing
  °C/W unit, a single 'Value' column in the absolute maximum table.
- After the first TI fix: **13 values marked verified were wrong**, because a lone
  number in a merged cell was always read as Min. Exactly the error the benchmark
  is built to catch. Fixed by always using x positions for merged cells.

**Result:** 79/80 correct, 0 verified-but-wrong. The miss: ST `Tstg` shares a
merged value cell with `TJ`.

**Also added:** part selection (worst case), LLM fallback (grounded, never
trusted alone, tested with a fake client, not yet measured), Streamlit GUI.

**Known limits:** TI's absolute maximum table on page 1 has no Symbol header and
is skipped (the LLM fallback flags that page). The fallback trigger also fires on
some chart and drawing pages.

## 2026-12-23 – Day 2: seven datasheets

**Added** an older IR-style Infineon sheet (IRFI4410Z), a second ST and TI sheet, and
Nexperia (PSMN1R0-30YLD). onsemi was skipped: its site only served an HTML page.

**What broke on the IR sheet:** Symbol-font glyphs instead of Ω/θ/Δ, `–––` for empty,
`± 30` in a Max column, conditions inside the symbol cell, and a whole table that
continued without a header (silently skipped). After fixing those, cell text from
neighbour rows leaked in (`Qgd` → `Qggds`, `Ciss` → `Cfiss`), and those values were
marked verified. Cause: `crop()` keeps characters that only touch the cell. Fix:
use characters whose centre is inside the cell.

**A fix that made things worse:** carrying merged value cells down (for ST `Tstg`)
made TI section titles inherit values, and made an ST row with a merged symbol
appear as a second `Tj`. 3 wrong values marked verified. Fixed by treating
one-cell rows as titles and flagging rows that inherit symbol and values together.

**Result:** 190/192 correct across 7 datasheets, 0 verified-but-wrong.

**Lesson:** every fix for one layout broke another. Without the benchmark, each
regression would have gone unnoticed.
