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
```

## Accuracy (measured, not claimed)

Extraction is scored against values labeled by hand (`data/gold/`):

| Datasheet | Labeled params | Precision | Recall | Verified but wrong |
|---|---|---|---|---|
| Infineon BSC014N06NS (page 5) | 19 | 1.00 | 1.00 | 0 |

This is one datasheet from one manufacturer, so the benchmark is still small.
Growing it with TI and ST datasheets (different table layouts) is the next step.

## Run it

```bash
pip install -e ".[dev]"
python scripts/fetch.py          # downloads the benchmark PDFs (not stored in git: copyright)
pytest                           # unit tests + real-datasheet benchmark
specguard extract data/pdfs/BSC014N06NS.pdf --part BSC014N06NS
specguard query "RDS(on)"
specguard check examples/measurements.csv
specguard eval data/pdfs/BSC014N06NS.pdf data/gold/BSC014N06NS.json
```

## Docs

- [Architecture and design decisions](docs/ARCHITECTURE.md)
- [Development log](docs/LEARNING_LOG.md)

## Roadmap

- [ ] Benchmark: 10+ datasheets from Infineon, TI, ST
- [ ] LLM fallback for tables the rule-based extractor cannot read; its output always goes through the same verify step
- [ ] Part selection: "all MOSFETs with VDS ≥ 60 V and RDS(on) < 2 mΩ" for a robot motor driver
- [ ] Desktop GUI
