# Held-out set

Put datasheets here that SpecGuard has never been run on. Label them first, commit the labels,
then run `python scripts/benchmark.py gold_heldout` once and record the result as-is.
After fixing anything based on them, move them to `data/gold/`: they are no longer held out.

Held-out v1 (2026-12-23, 3 datasheets, 114 values): crash on first run; after the crash fix
68/114 correct (60%), 15 wrong values marked verified. Now in `data/gold/`.

Held-out v2 (2026-12-25, Vishay SiR622DP, Toshiba TPH1R306PL, onsemi NTTFS5826NL, 141 values):
89/141 correct (63%), 4 wrong values marked verified. Now in `data/gold/`.

Held-out v3 (2026-12-25, sensors: Infineon TLE4964-1M, Allegro ACS712, TI TMP117, 79 values at the time):
71/79 correct (90%), 11 wrong values marked verified as scored; 3 of those were correct values missing from my
labels, so 8 real. Now in `data/gold/`.

Held-out v4 (2026-12-25, Microchip MCP3008 ADC, Analog Devices AD8605 op-amp, Infineon TLS205B0EJ LDO, 91 values):
6/91 correct (7%), 8 wrong values marked verified. Now in `data/gold/`.
