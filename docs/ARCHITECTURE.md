# Architecture

## 1. Pipeline

```
PDF ──► extract.py ──► verify.py ──► db.py (SQLite) ──► check.py ──► report
                                          ▲
                              measurements.csv
select.py: part selection on the stored limits (worst case)
llm.py: optional fallback for pages the rules cannot read
evaluate.py: compares extract.py output with hand-labeled gold data
cli.py / app.py: command line and GUI, both thin front ends over the same functions
```

Each step is a plain function with one input and one output. This makes each step
testable on its own and easy to replace (e.g. a different extractor for TI layouts).

| File | Input | Output | Responsibility |
|---|---|---|---|
| `units.py` | `"‑20"`, `"mΩ"` | `-20.0`, `("Ω", 1e-3)` | parse numbers and units |
| `extract.py` | PDF path | `list[Parameter]` | find tables, split rows, rebuild conditions |
| `verify.py` | `Parameter` | same, with `issues` | sanity checks |
| `db.py` | `list[Parameter]` | rows in SQLite | store, query |
| `check.py` | CSV + DB | `list[Result]` | compare values with limits |
| `text_tables.py` | page | `list[Parameter]` | fallback for tables without ruling lines |
| `select.py` | constraints | qualifying parts | worst-case part selection |
| `llm.py` | page text | `list[Parameter]` | fallback, grounded, always needs_review |
| `evaluate.py` | predictions + gold | precision/recall | measure quality |

## 2. Data model

One row = one limit under one set of test conditions.

```
parameters(id, part, page, name, symbol, min, typ, max, unit, base_unit,
           conditions, status, issues)
```

- `min/typ/max` are in **SI base units**. 1.45 mΩ and 1450 µΩ are the same number,
  so comparisons and SQL range queries work across datasheets.
- `unit` keeps what the datasheet printed, for display and debugging.
- `page` + `conditions` = **provenance**: every number can be traced back to where
  it came from. An engineer will not trust a number they cannot check.
- `status` is `verified` or `needs_review`; `issues` says why (JSON list).
- Indexes on `symbol` and `part`, because every query filters on those.

## 3. Key decisions (and the alternatives)

**Rule-based extraction first, LLM later.**
Rules are deterministic (same input, same output), free, fast, and their failures
are explainable. An LLM is better on messy layouts but can invent a number that
looks right. Plan: rules first; LLM only as a fallback, and its output must pass the
same `verify.py` checks and the same benchmark.

**"Not sure" is a valid answer.**
The most dangerous error is a wrong value marked as correct, so `evaluate.py`
reports `verified_but_wrong` separately. Lower recall is acceptable; a wrong
"verified" value is not.

**SQLite, not PostgreSQL (for now).**
One file, zero setup, ships with Python, full SQL, transactions. Enough for one user
and thousands of datasheets. Switch to PostgreSQL when several users write at the
same time (SQLite allows one writer at a time) or when it becomes a web service.

**Idempotent import.**
`db.save` deletes the part's old rows and inserts the new ones in **one transaction**.
Importing the same PDF twice gives the same database, and a crash halfway leaves the
old data untouched (atomicity).

**PDFs are not in git.**
They are copyrighted. `data/datasheets.txt` lists the URLs; `scripts/fetch.py`
downloads them. Gold labels (just numbers) are committed.

**Worst case in selection.** `>=` uses the guaranteed min and `<=` the guaranteed max.
Typical values are what most chips do; a design must work for every chip.

**LLM output is never trusted on its own.** Every number it returns must appear on
the page (grounding check against invented values), and all LLM rows are stored as
`needs_review`. Tests use a fake client, so they run without a key or network.

## 4. What the real datasheets taught us

Found while running on Infineon BSC014N06NS, each now handled in code:

1. **Subscripts.** `V_GS` is stored as a big `V` and a smaller `GS` a few points
   lower. Plain text extraction gives `"V =0 V\nGS"`. `text_with_subscripts()`
   attaches small characters to the line above and sorts by x position.
2. **Several values in one cell.** `IDSS typ "0.5\n10"` means 0.5 µA at 25 °C and
   10 µA at 125 °C. One table row becomes two `Parameter`s, paired with the matching
   condition line. If the counts do not match, the row is marked `needs_review`.
3. **One character, two meanings.** Infineon uses U+2011 (non-breaking hyphen) both
   for "no value" (`‑`) and as a minus sign (`‑20`).
4. **Name and conditions outside the table.** Infineon draws lines only around
   Symbol…Unit. The extractor crops the page left and right of each row.
5. **µ vs μ.** The micro sign (U+00B5) and Greek mu (U+03BC) look the same; both map to 1e-6.
6. **ST: merged cells.** One unit or condition cell spans several rows. pdfplumber
   returns `None` for the covered cells (an empty cell is `""`), so `None` means
   "same as the row above" and those fields are carried down.
7. **ST: footnote marks** like `VSD (1)` are stripped from symbols.
8. **TI: no Symbol column.** Symbol and name share one cell (`BV Drain-to-source
   voltage` with subscript `DSS`); the subscript-aware text gives `BVDSS ...`.
9. **TI: no vertical lines.** pdfplumber cannot see column borders, so Min/Typ/Max
   land in one cell. Each number goes to the nearest Min/Typ/Max header by x position.
   A lone number (`1`) in such a cell was first read as Min, which made 13 wrong values
   look verified. Rule now: merged value cell → always use positions.
10. **IR layout: Symbol font.** Ω, θ and Δ are stored as private-use characters
    (U+F057, U+F071, U+F044); `–––` means no value; `± 30` sits in the Max column.
11. **IR layout: conditions in the symbol cell** (`ID @ TC = 25°C`): split at `@`.
12. **IR layout: a table continues without its header.** If a header-less table has
    the same column count as the previous parameter table on the page, it reuses
    that table's column map.
13. **Text leaking from neighbour rows.** `page.crop()` keeps characters that only
    touch the box, so `Qgd` read as `Qggds`. Cell text now uses only characters whose
    centre lies inside the cell.
14. **Section titles vs merged rows.** A row with all value cells merged (`None`)
    is either a title like `DYNAMIC CHARACTERISTICS` (one filled cell: skip) or a
    parameter sharing the values above (ST `Tstg`: carry the values down). If the
    symbol is merged too, we cannot know it, so the row is `needs_review`.
15. **Symbol inside the name (TI gate drivers):** "Minimum operating V_OFF voltage after
    supply start". The symbol is found by font: normal-size letters directly followed by
    smaller subscript letters. Small footnote marks like `(1)` are ignored.
16. **Empty vs merged symbol cell.** pdfplumber returns `None` both for a cell merged
    from above and for one it cannot see. Only the table geometry (a cell that starts in
    an earlier row and covers this one) allows inheriting the symbol above. Otherwise
    the row has no symbol and is `needs_review`. Before this, TI's "Peak pullup current"
    rows took the symbol `VLOH` and were marked verified.
17. **Offset header grid (ST STL8N10F7):** header cells and data cells sit on different
    grid columns. When every header column is empty of data, headers are matched to data
    columns by x position.

## 5. How accuracy is measured

- **Development set** (`data/gold/`): datasheets I look at while fixing the extractor.
  Its score is optimistic by construction.
- **Held-out set** (`data/gold_heldout/`): unseen datasheets, labeled and committed
  before the first run, run once, result recorded as-is. After any fix based on them,
  they move to the development set.
- Every run checks all datasheets, so a fix for one layout that breaks another shows up
  at once (regression test).
- Labels come from a different tool than the parser (TI HTML viewer, poppler
  `pdftotext`), so the parser is never graded against its own reading.

Held-out v1 showed the gap: development 241/241, held-out 68/114 with 15
verified-but-wrong. Held-out v2 (three new manufacturers): 89/141, 4 verified-but-wrong.

Held-out v4 (ADC, op-amp, LDO): 6/91, 8 verified-but-wrong: Analog Devices tables have no
ruling lines, which led to the text-position reader.

Held-out v3 (sensors): 71/79, 11 verified-but-wrong as scored (8 real; 3 were label
omissions of mine).

**Rows that go to review on purpose** (better unsure than wrong): unreadable `(cid:N)`
glyphs; limits written as expressions (`0.7 * (V+)`); two numbers in one value cell;
tables with several Min/Max column groups; unit prefixes printed apart from their unit;
continuation tables that cannot be matched to their header with certainty.

**Unreadable glyphs.** Some PDFs use fonts with no Unicode map; pdfplumber writes
`(cid:N)`. The same N means different characters in different PDFs, so SpecGuard does not
guess: any `(cid:` in a symbol or unit makes the row `needs_review`.

## 6. Scaling it up (system design)

Today: a CLI on one laptop. If Infineon wanted this as an internal service for
10,000 datasheets and 200 engineers:

```
            ┌────────────┐   upload    ┌───────────────┐
 Engineer ─►│ Web UI/API │────────────►│ Object storage│  (PDFs, by SHA-256)
            │ (FastAPI)  │             └───────────────┘
            └─────┬──────┘
                  │ job id
                  ▼
            ┌────────────┐  pull   ┌───────────────────┐
            │  Queue     │────────►│ Extraction workers│ ×N (CPU-bound)
            │ (Redis/RMQ)│         └─────────┬─────────┘
            └────────────┘                   │ write
                                             ▼
                                     ┌──────────────┐
                                     │ PostgreSQL   │◄── check / query API
                                     └──────────────┘
```

- **Why a queue?** Extraction takes seconds per PDF. The API answers at once with a
  job id; workers process in the background. If a worker crashes, the job goes back
  to the queue (at-least-once delivery). That is safe only because import is
  idempotent.
- **Deduplication:** the PDF's SHA-256 is its key. The same PDF uploaded twice is
  processed once (and a cached LLM answer is reused).
- **Scaling:** workers are stateless, so add more machines (horizontal scaling).
  Python's GIL limits threads on CPU work, so use processes or separate machines.
- **Rough numbers:** 10,000 PDFs × ~3 s = 8.3 CPU-hours: one night on 4 workers.
  ~50 limits per PDF → 500,000 rows: small for PostgreSQL with indexes.
- **Review workflow:** `needs_review` rows go to a review screen; a human fix is
  stored and also becomes new gold data for the benchmark.
