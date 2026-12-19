"""Runs only after `python scripts/fetch.py` has downloaded the real PDFs."""
import pathlib

import pytest

from specguard.evaluate import evaluate, load_gold
from specguard.extract import extract

ROOT = pathlib.Path(__file__).resolve().parent.parent
PDF = ROOT / "data" / "pdfs" / "BSC014N06NS.pdf"


@pytest.mark.skipif(not PDF.exists(), reason="run scripts/fetch.py first")
def test_bsc014n06ns_benchmark():
    gold = load_gold(str(ROOT / "data" / "gold" / "BSC014N06NS.json"))
    predicted = [p for p in extract(str(PDF), "BSC014N06NS") if p.page in gold["pages"]]
    score = evaluate(predicted, gold["parameters"])
    assert score["verified_but_wrong"] == 0
    assert score["recall"] >= 0.9
