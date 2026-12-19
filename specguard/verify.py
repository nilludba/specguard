"""Step 2: sanity checks. A value that fails any check is marked needs_review.

The point: it is better to say "I am not sure" than to store a wrong number
as if it were correct. evaluate.py measures how often we still get it wrong.
"""
import re

from .models import Parameter


def verify(p: Parameter) -> Parameter:
    if p.base_unit is None:
        p.issues.append(f"unknown unit {p.unit!r}")
    values = [v for v in (p.min, p.typ, p.max) if v is not None]
    if not values:
        p.issues.append("no values")
    if values != sorted(values):
        p.issues.append("min/typ/max not in order")
    # 'ID,pulse' is one symbol (lowercase subscript); 'T,Tjstg' is two merged symbols.
    if re.search(r"[,;]\s*[A-Z]", p.symbol):
        p.issues.append("symbol looks like several symbols merged")
    return p
