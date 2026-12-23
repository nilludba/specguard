# SpecGuard

**Turns semiconductor datasheets into a verified database of limits, then checks
your measurement or simulation results against those limits automatically.**

## The problem

A power MOSFET datasheet is 10–150 pages. The numbers engineers need
(maximum ratings, on-resistance, threshold voltage, leakage currents) sit in tables,
each with its own **test conditions** (e.g. `RDS(on) max 1.45 mΩ at VGS=10 V`, but
`2.2 mΩ at VGS=6 V`). Today these numbers are often copied by hand into Excel and
compared by hand with lab or simulation results. That is slow, and a copy error or
a mixed-up test condition is easy to miss.

## What SpecGuard does

```mermaid
flowchart LR
    PDF[Datasheet PDF] --> E[1. Extract<br/>tables + conditions]
    E --> V[2. Verify<br/>sanity checks]
    V --> DB[(3. SQLite<br/>SI units)]
    CSV[Measured / simulated<br/>values CSV] --> C[4. Check]
    DB --> C
    C --> R[Pass/Fail report<br/>with page + conditions]
```

1. **Extract** – finds parameter tables, splits cells that hold several values for
   several test conditions, and rebuilds conditions like `VGS=10 V, ID=50 A`
   (subscripts in PDFs are stored as separate, smaller text).
2. **Verify** – every value is checked (known unit, `min ≤ typ ≤ max`, symbol not
   merged, value count matches condition count). Doubtful values are stored as
   `needs_review` instead of being silently trusted.
3. **Store** – all values in SI base units (1.45 mΩ → 0.00145 Ω), so parts from
   different datasheets can be compared with SQL.
4. **Check** – a CSV of measured values is checked against the limits, including
   the right test condition. Every verdict links back to the datasheet page.
5. **Select** – find parts that meet worst-case requirements, e.g. MOSFETs for a
   robot motor driver: `V(BR)DSS ≥ 40 V` and `RDS(on) ≤ 3 mΩ`. Only guaranteed
   min/max values count, never typical ones.

Works on five table layouts from four manufacturers: Infineon OptiMOS (name and
conditions outside the table), older Infineon/IR (Symbol-font glyphs, conditions in
the symbol cell, headerless continuation tables), ST (merged cells, footnote marks),
TI (no Symbol column, no vertical lines, so Min/Typ/Max are told apart by x position)
and Nexperia.

## Example

```
$ specguard extract data/pdfs/BSC014N06NS.pdf --part BSC014N06NS
41 parameters stored, 1 need review
  p.3 T,Tjstg: symbol looks like several symbols merged

$ specguard check examples/measurements.csv
| Part        | Symbol  | Value   | Result    | Limit                                          |
| BSC014N06NS | RDS(on) | 1.38 mΩ | PASS      | [-inf, 0.00145] Ω @ VGS=10 V, ID=50 A (page 5) |
| BSC014N06NS | RDS(on) | 2.4 mΩ  | FAIL      | [-inf, 0.0022] Ω @ VGS=6 V, ID=12.5 A (page 5) |
| BSC014N06NS | IDSS    | 0.8 µA  | AMBIGUOUS | two limits (Tj=25 °C / 125 °C): say which      |

$ specguard select 'V(BR)DSS>=40V' 'RDS(on)<=3mΩ'
2 part(s) meet all constraints (worst case: guaranteed min/max)
BSC014N06NS
   V(BR)DSS>=40V        60 V @ VGS=0 V, ID=1 mA (p.5)
   RDS(on)<=3mΩ         0.00145 Ω @ VGS=10 V, ID=50 A (p.5)
CSD18540Q5B
   V(BR)DSS>=40V        60 V @ VGS = 0 V, ID = 250 μA (p.3)
   RDS(on)<=3mΩ         0.0022 Ω @ VGS = 10 V, ID = 28 A (p.3)
```
(STL110N10F7 is excluded: its worst-case RDS(on) is 6 mΩ.)

## Accuracy (measured, not claimed)

Extraction is scored against values labeled by hand, from sources independent of the
parser (TI's HTML datasheet, poppler's `pdftotext`, a separate PDF-to-markdown
converter). The number that matters most is **verified but wrong**: a wrong value the
tool marks as trustworthy. The goal is 0.

**Held-out test (the honest number).** Three datasheets SpecGuard had never seen were
labeled and committed *before* the first run (see the git history):

| Held-out v1 (2026-12-23) | Labeled | Correct | Verified but wrong |
|---|---|---|---|
| Infineon IPT015N10N5, ST STL8N10F7, TI UCC27211 | 114 | **68 (60%)** | **15** |

The first run even crashed. The development set at that time scored 241/241, so the
extractor was overfitted to the datasheets it was tuned on. The failures came from 5
general bugs (e.g. a row with no printed symbol took the symbol of the row above),
all fixed; see [the log](docs/LEARNING_LOG.md). Those 3 sheets were then moved into
the development set, so a new held-out set is needed for the next honest number
(`data/gold_heldout/`).

**Development set** (the extractor was tuned on these, so expect this to be optimistic):

| Datasheet | Type | Manufacturer / layout | Labeled | Correct | Verified but wrong |
|---|---|---|---|---|---|
| BSC014N06NS | MOSFET | Infineon OptiMOS | 19 | 19 | 0 |
| IPT015N10N5 | MOSFET | Infineon OptiMOS 5 | 36 | 34 | 0 |
| IRFI4410Z | MOSFET | Infineon (older IR layout) | 40 | 40 | 0 |
| 2EDN752x | gate driver | Infineon EiceDRIVER | 22 | 22 | 0 |
| STL110N10F7 | MOSFET | ST | 35 | 35 | 0 |
| STL220N6F7 | MOSFET | ST | 33 | 33 | 0 |
| STL8N10F7 | MOSFET | ST (offset header grid) | 34 | 33 | 0 |
| CSD18540Q5B | MOSFET | TI | 26 | 26 | 0 |
| CSD19536KCS | MOSFET | TI | 25 | 25 | 0 |
| UCC27517 | gate driver | TI | 27 | 27 | 0 |
| UCC27211 | gate driver | TI | 44 | 44 | 0 |
| PSMN1R0-30YLD | MOSFET | Nexperia | 14 | 14 | 0 |
| **Total** | | **12 datasheets, 4 manufacturers** | **355** | **352 (99%)** | **0** |

Run it yourself: `python scripts/fetch.py && python scripts/benchmark.py`. The 3 misses
are temperature rows where one cell names two symbols (`Tj,Tstg`); they are marked
`needs_review`, never stored as verified.

## Run it

```bash
pip install -e ".[dev]"          # add ,gui and/or ,llm for the extras
python scripts/fetch.py          # downloads the benchmark PDFs (not stored in git: copyright)
pytest                           # unit tests + real-datasheet benchmark
specguard extract data/pdfs/BSC014N06NS.pdf --part BSC014N06NS
specguard query "RDS(on)"
specguard check examples/measurements.csv
specguard select 'V(BR)DSS>=40V' 'RDS(on)<=3mΩ'
specguard eval data/pdfs/CSD18540Q5B.pdf data/gold/CSD18540Q5B.json
specguard extract some.pdf --part X --llm   # LLM fallback, needs ANTHROPIC_API_KEY
streamlit run app.py                         # GUI
```

## Docs

- [Architecture and design decisions](docs/ARCHITECTURE.md)
- [Development log](docs/LEARNING_LOG.md)

## Roadmap

- [x] Benchmark: 7 datasheets, 4 manufacturers, 192 hand-labeled values
- [x] Part selection with worst-case limits
- [x] Optional LLM fallback (grounded, always needs review)
- [x] GUI (Streamlit)
- [x] Gate drivers (TI, Infineon)
- [x] Held-out test with labels committed before the first run
- [ ] Held-out v2: new unseen datasheets, ideally new manufacturers (onsemi, Vishay)
- [ ] Sensors and other device types
- [ ] Split comma-joined symbols ('Tj,Tstg') into two parameters
- [ ] Label Nexperia's characteristics pages (5–6)
- [ ] Measure the LLM fallback on the benchmark (needs an API key)
- [ ] TI absolute maximum ratings table (page 1, no Symbol header: currently skipped)
