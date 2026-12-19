"""Optional LLM fallback for pages the rule-based extractor cannot read.

Safety rules, because an LLM can return a number that looks right but is not:
1. It only sees pages where the rules found nothing but the text looks like a
   parameter table (Min, Max, and 'characteristic' or 'rating').
2. Grounding: every number it returns must literally appear on that page.
   If not, the value is flagged (likely invented).
3. Every LLM value is stored as needs_review. A human confirms it, and it never
   counts as 'verified' on its own.

Needs `pip install anthropic` and ANTHROPIC_API_KEY. Model: SPECGUARD_MODEL env var.
"""
import json
import os
import re

import pdfplumber

from .models import Parameter
from .units import normalize_dashes, parse_number, parse_unit
from .verify import verify

PROMPT = """Below is the text of one page of a semiconductor datasheet.
Extract every electrical parameter limit as a JSON array. One object per value row:
{"symbol": "RDS(on)", "name": "...", "min": null, "typ": "1.2", "max": "1.45",
 "unit": "mΩ", "conditions": "VGS=10 V, ID=50 A"}
Copy numbers exactly as printed, as strings. Use null when the datasheet has no value.
If a row has values for two test conditions, output two objects.
Output only the JSON array.

PAGE TEXT:
"""


def pages_needing_fallback(pdf_path: str, rule_params: list[Parameter]) -> list[int]:
    done = {p.page for p in rule_params}
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for no, page in enumerate(pdf.pages, start=1):
            text = (page.extract_text() or "").lower()
            # package drawings also have Min/Max columns (in mm), so also require
            # a word that only parameter tables use
            if no not in done and "min" in text and "max" in text \
                    and ("characteristic" in text or "rating" in text):
                pages.append(no)
    return pages


def _default_client():
    import anthropic  # optional dependency, imported only when the fallback is used
    return anthropic.Anthropic()


def extract_page_with_llm(page_text: str, page_no: int, part: str, client=None) -> list[Parameter]:
    client = client or _default_client()
    reply = client.messages.create(
        model=os.environ.get("SPECGUARD_MODEL", "claude-sonnet-5-5"),
        max_tokens=4000,
        messages=[{"role": "user", "content": PROMPT + page_text}],
    )
    text = reply.content[0].text
    rows = json.loads(text[text.index("["): text.rindex("]") + 1])

    page_numbers = set(re.findall(r"\d+(?:\.\d+)?", normalize_dashes(page_text)))
    out = []
    for r in rows:
        unit = r.get("unit") or ""
        parsed = parse_unit(unit)
        scale = parsed[1] if parsed else 1.0
        p = Parameter(part=part, page=page_no, symbol=(r.get("symbol") or "").replace(" ", ""),
                      unit=unit, base_unit=parsed[0] if parsed else None,
                      name=r.get("name") or "", conditions=r.get("conditions") or "",
                      issues=[f"from LLM fallback: confirm on page {page_no}"])
        for key in ("min", "typ", "max"):
            raw = r.get(key)
            try:
                num = parse_number(None if raw is None else str(raw))
            except ValueError:
                p.issues.append(f"{key}: cannot parse {raw!r}")
                continue
            if num is not None and str(abs(num)).removesuffix(".0") not in page_numbers \
                    and normalize_dashes(str(raw)).lstrip("-") not in page_numbers:
                p.issues.append(f"{key}={raw} not found on page (possibly invented)")
            setattr(p, key, None if num is None else num * scale)
        out.append(verify(p))
    return out


def llm_fallback(pdf_path: str, part: str, rule_params: list[Parameter], client=None) -> list[Parameter]:
    params = []
    with pdfplumber.open(pdf_path) as pdf:
        for no in pages_needing_fallback(pdf_path, rule_params):
            params += extract_page_with_llm(pdf.pages[no - 1].extract_text() or "", no, part, client)
    return params
