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
