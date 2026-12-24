"""Measure extraction quality against hand-labeled values ("gold" data).

Gold file: JSON with "pages" (which pages were labeled) and "parameters", a list
of {"symbol", "unit", "min", "typ", "max"} as printed (null for '-'). A predicted parameter counts as correct when the
symbol and all three values match one gold entry (each gold entry used once).

Reported numbers:
  precision          correct / extracted      (how much of what we output is right)
  recall             correct / gold           (how much of the datasheet we found)
  verified_but_wrong rows marked 'verified' that are wrong. This is the dangerous
                     error, because a user would trust it. Goal: 0.
"""
import json
import math

from .models import Parameter
from .units import parse_unit


def _close(a, b) -> bool:
    return (a is None and b is None) or (a is not None and b is not None and math.isclose(a, b, rel_tol=1e-6))


def _gold_to_base(g: dict) -> dict:
    parsed = parse_unit(g["unit"])
    scale = parsed[1] if parsed else 1.0  # unknown unit (mT, ppm/K): compare printed numbers
    return {**g, **{k: None if g[k] is None else g[k] * scale for k in ("min", "typ", "max")}}


def evaluate(predicted: list[Parameter], gold: list[dict]) -> dict:
    remaining = [_gold_to_base(g) for g in gold]
    correct = verified_wrong = 0
    for p in predicted:
        hit = next((g for g in remaining if g["symbol"] == p.symbol
                    and all(_close(getattr(p, k), g[k]) for k in ("min", "typ", "max"))), None)
        if hit:
            correct += 1
            remaining.remove(hit)
        elif p.status == "verified":
            verified_wrong += 1
    return {
        "extracted": len(predicted),
        "gold": len(gold),
        "correct": correct,
        "precision": round(correct / len(predicted), 3) if predicted else 0.0,
        "recall": round(correct / len(gold), 3) if gold else 0.0,
        "verified_but_wrong": verified_wrong,
        "missed": [g["symbol"] for g in remaining],
    }


def load_gold(path: str) -> dict:
    """Returns {"pages": [...], "parameters": [...]}. Only labeled pages are scored."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)
