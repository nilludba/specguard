"""Benchmark on real datasheets. Runs only after `python scripts/fetch.py` has downloaded the PDFs."""
import pathlib

import pytest

from specguard.evaluate import evaluate, load_gold
from specguard.extract import extract

ROOT = pathlib.Path(__file__).resolve().parent.parent
PARTS = sorted(p.stem for p in (ROOT / "data" / "gold").glob("*.json"))


@pytest.mark.parametrize("part", PARTS)
def test_benchmark(part):
    pdf = ROOT / "data" / "pdfs" / f"{part}.pdf"
    if not pdf.exists():
        pytest.skip("run scripts/fetch.py first")
    gold = load_gold(str(ROOT / "data" / "gold" / f"{part}.json"))
    predicted = [p for p in extract(str(pdf), part) if p.page in gold["pages"]]
    score = evaluate(predicted, gold["parameters"])
    assert score["verified_but_wrong"] == 0
    # 0.8, not higher: some sheets keep values at needs_review on purpose (onsemi unreadable
    # glyphs, Hall switch units printed apart from their prefix). The line that matters is above.
    assert score["recall"] >= 0.8
