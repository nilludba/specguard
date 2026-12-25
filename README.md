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

Tested on 24 datasheets from 10 manufacturers: MOSFETs, gate drivers, sensors, an ADC,
an op-amp and an LDO regulator. Tables drawn without ruling lines (Analog Devices) are read
from text positions. Each layout brought its own problems:
names and conditions outside the table (Infineon), Symbol-font glyphs (older IR),
merged and offset cells (ST), no Symbol column and no vertical lines (TI), symbols
hidden inside the name (TI gate drivers), one table per row (onsemi).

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

**Held-out tests (the honest numbers).** Datasheets SpecGuard had never seen, labeled and
committed *before* the first run (see the git history), run once, recorded as-is:

| Blind run | Datasheets | Labeled | Correct | Verified but wrong |
|---|---|---|---|---|
| v1 (2026-12-23) | Infineon IPT015N10N5, ST STL8N10F7, TI UCC27211 | 114 | 68 (60%) | 15 |
| v2 (2026-12-25) | Vishay SiR622DP, Toshiba TPH1R306PL, onsemi NTTFS5826NL | 141 | 89 (63%) | 4 |
| v3 (2026-12-25) | sensors: Infineon TLE4964-1M, Allegro ACS712, TI TMP117 | 79 | 71 (90%) | 11 (8 real*) |
| v4 (2026-12-25) | ADC, op-amp, LDO: Microchip MCP3008, Analog Devices AD8605, Infineon TLS205B0EJ | 91 | **6 (7%)** | 8 |

\* 3 of the 11 were correct values missing from my labels (a table I had missed); the
labels were corrected afterwards and the note is in `data/gold/TMP117.json`.

Recall on unseen layouts went from about 60% to 90%, but wrong-and-trusted values did
not go to zero: each new device type still found a new way to fool the extractor
(limits written as expressions like `0.7 * (V+)`, a `µ` printed apart from its `A`,
`1 400` read as 1400). The lesson so far: every blind run finds new failure modes, so
the held-out test is the number to trust, not the development score.

v4 was the worst run: Analog Devices draws tables without ruling lines, so the table finder
saw nothing, and Microchip names its symbol column `Sym`, so name words became symbols. That
led to a second reader that works from text positions (`specguard/text_tables.py`). After each blind run the causes were fixed and
those sheets moved into the development set, so the next honest number needs a new
held-out set (`data/gold_heldout/`).

**Development set** (the extractor was tuned on these, so this is optimistic):
24 datasheets, 10 manufacturers (Infineon, ST, TI, Nexperia, Vishay, Toshiba, onsemi,
Allegro, Microchip, Analog Devices): MOSFETs, gate drivers, sensors, an ADC, an op-amp and an
LDO regulator: **652 of 677 values correct, 0 verified but wrong.** Every miss is a value marked `needs_review` instead of guessed, e.g. onsemi
glyphs the PDF font does not map to text (`(cid:N)`: µ vs m would be a 1000× error) and
the Hall switch table whose `µ` prefixes are printed apart from their units.

Run it yourself: `python scripts/fetch.py && python scripts/benchmark.py`.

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
- [x] Held-out v2: Vishay, Toshiba, onsemi
- [x] Held-out v3: sensors (Hall switch, current sensor, temperature sensor)
- [x] Held-out v4: ADC, op-amp, LDO
- [x] Reader for tables without ruling lines
- [ ] Held-out v5: new unseen datasheets (the next honest number)
- [ ] Sensors and other device types
- [x] Split comma-joined symbols ('Tj,Tstg') into two parameters
- [ ] Label Nexperia's characteristics pages (5–6)
- [ ] Measure the LLM fallback on the benchmark (needs an API key)
- [ ] TI absolute maximum ratings table (page 1, no Symbol header: currently skipped)
