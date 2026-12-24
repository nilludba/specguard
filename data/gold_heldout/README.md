# Held-out set

Put datasheets here that SpecGuard has never been run on. Label them first, commit the labels,
then run `python scripts/benchmark.py gold_heldout` once and record the result as-is.
After fixing anything based on them, move them to `data/gold/`: they are no longer held out.

Held-out v1 (2026-12-23, 3 datasheets, 114 values): crash on first run; after the crash fix
68/114 correct (60%), 15 wrong values marked verified. Now in `data/gold/`.

Held-out v2 (2026-12-25, Vishay SiR622DP, Toshiba TPH1R306PL, onsemi NTTFS5826NL, 141 values):
89/141 correct (63%), 4 wrong values marked verified. Now in `data/gold/`.
