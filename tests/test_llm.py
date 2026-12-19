"""The LLM fallback is tested with a fake client: no API key or network needed."""
import json
from types import SimpleNamespace

from specguard.llm import extract_page_with_llm

PAGE = "Gate threshold voltage VGS(th) 2.1 2.8 3.3 V VDS=VGS, ID=120 µA"


class FakeClient:
    def __init__(self, rows):
        text = "Here you go:\n" + json.dumps(rows)
        self.messages = SimpleNamespace(create=lambda **_: SimpleNamespace(content=[SimpleNamespace(text=text)]))


def test_llm_values_are_parsed_but_never_verified():
    rows = [{"symbol": "VGS(th)", "min": "2.1", "typ": "2.8", "max": "3.3", "unit": "V", "conditions": "VDS=VGS"}]
    [p] = extract_page_with_llm(PAGE, 7, "X", FakeClient(rows))
    assert (p.min, p.typ, p.max) == (2.1, 2.8, 3.3)
    assert p.status == "needs_review"
    assert not any("not found on page" in i for i in p.issues)


def test_invented_number_is_flagged():
    rows = [{"symbol": "VGS(th)", "min": "2.1", "typ": "2.8", "max": "3.9", "unit": "V"}]
    [p] = extract_page_with_llm(PAGE, 7, "X", FakeClient(rows))
    assert any("max=3.9 not found on page" in i for i in p.issues)
