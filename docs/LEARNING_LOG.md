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

## 2026-12-23 – Day 2, evening: gate drivers and the held-out test

**Gate drivers** (TI UCC27517, Infineon 2EDN752x) broke two assumptions: TI writes the
symbol anywhere in the name cell (fixed by reading the font: base letters + smaller
subscript letters), and test conditions span two columns merged sideways. Also found:
my own gold label for ST220 `Tstg` was wrong (the PDF prints one merged `Tj` cell);
the label was removed and the mistake noted in the file.

**The development set reached 241/241.** That looked too good, because I had tuned the
extractor on exactly those datasheets. So I made a held-out set: 3 new datasheets,
labeled from `pdftotext` and committed before SpecGuard ever ran on them.

**Held-out result:** first run crashed. After fixing only the crash: **68/114 correct,
15 wrong values marked verified.** Overfitting, measured.

**Causes (all general, none specific to one sheet):** `crop()` failing on a table
outside the page box; rows with no printed symbol inheriting the symbol above; an ST
header grid offset from its data grid; spaces inside symbols; a control character in
`Tj,Tstg`. One fix (header alignment) first broke TI completely (57 verified-but-wrong
on the development set), which the regression run caught immediately.

**After the fixes:** 352/355 on all 12 sheets, 0 verified-but-wrong. These 3 sheets
are now development data. The next honest number needs a new held-out set.

**Lesson:** a score on data you tuned on is not a result. The held-out number (60%) is
the one to quote, together with how it was fixed.

## 2026-12-25 – Day 3: held-out v2, three new manufacturers

Vishay SiR622DP, Toshiba TPH1R306PL, onsemi NTTFS5826NL: labeled from `pdftotext`,
labels committed, then one run. **89/141 correct (63%), 4 wrong values marked verified.**
v1 was 60% with 15. Recall on new layouts did not improve, but trusted errors dropped a lot.

**Causes:** onsemi's font has no Unicode map, so θ, Ψ, µ and Ω came out as `(cid:N)`
(and one of those got stored as verified); Vishay's `ΔVDS/TJ` came out as `ΔV/TDSJ`
(interleaved subscripts in the symbol cell); new header words `Rating` and `Limit`;
onsemi splits one table into one small table per row; `TJ, Tstg` in one cell; Vishay
footnote letters after values (`12.6 b, c`).

**A fix that regressed:** matching continuation tables by x position broke the IR sheet
(12 values lost). Fixed by keeping index matching when the column count is unchanged.

**Decision:** I do not guess what `(cid:N)` means. In this PDF `(cid:4)A` is µA, but the
text alone cannot prove it, and mA vs µA is a 1000× error. Those rows stay needs_review.

**After fixes:** 18 datasheets, 488/496, 0 verified-but-wrong. v2 is now development data.

## 2026-12-25 – Day 3, later: held-out v3, sensors

Infineon TLE4964-1M (Hall switch), Allegro ACS712 (current sensor), TI TMP117
(temperature sensor). Blind run: **71/79 correct (90%)**, but **11 wrong values marked
verified**. Recall was much better than v1/v2; safety was worse.

**My own mistake:** 3 of the 11 were correct values I had not labeled. My `pdftotext`
read of TMP117 page 7 was cut off, so I missed the timing table. The labels were
corrected and the mistake noted in the gold file. Real count: 8.

**New failure modes (all dangerous):**
- `0.7 * (V+)` read as "min 0.7 V": a limit relative to the supply stored as a number
- `1 400` (min 1, max 400 kHz in one cell) parsed as 1400: `parse_number` removed spaces
- the Hall switch prints the `µ` of `µA` inside the next row's cell, so 10 µA became 10 A
  (off by a million) and was marked verified. Geometry cannot tie the `µ` to its row, so
  any table with a detached unit prefix now goes to review
- TMP117's timing table header is a separate small table; matching its columns to an
  earlier header collapsed Max into Min

**After fixes:** v3 80/90, development 568/586 (21 datasheets), both 0 verified-but-wrong.

**Lesson:** three blind runs, three sets of new failure modes. The development score
will always look good; the next blind run is what shows the real state.

## 2026-12-25 – Day 3, night: held-out v4, the worst run

Microchip MCP3008 (ADC), Analog Devices AD8605 (op-amp), Infineon TLS205B0EJ (LDO).
Blind run: **6/91 correct (7%), 8 wrong values marked verified.**

**Why so bad:** the extractor assumed every table has ruling lines. Analog Devices draws
its tables with shaded rectangles only, so no table was found at all. Microchip calls the
symbol column `Sym`, so the "first word is the symbol" fallback produced `Low`, `Pin`,
`CS`, all marked verified. The Infineon LDO prints each row as its own small table.

**What I built:** `text_tables.py`, a second reader that works from text positions: find
the header line, group characters into lines, cut columns at the header words. Two bugs
in it before it worked: column cuts at header centres sent condition text into the
Symbol column, and stripping a trailing "s" (for "Units") broke "Conditions".

**After fixes:** v4 84/91, development 652/677 on 24 datasheets, both 0 verified-but-wrong.

**Lesson:** the biggest gaps were not in the details but in an assumption ("tables have
lines") that held for the first 21 datasheets and failed on the 22nd.
