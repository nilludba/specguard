"""Score the extractor on every labeled datasheet and print a markdown table.

    python scripts/fetch.py && python scripts/benchmark.py            # development set
    python scripts/benchmark.py gold_heldout                            # held-out set
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from specguard.evaluate import evaluate, load_gold  # noqa: E402
from specguard.extract import extract  # noqa: E402

total = {"gold": 0, "correct": 0, "extracted": 0, "verified_but_wrong": 0}
print("| Datasheet | Pages | Labeled | Correct | Precision | Recall | Verified but wrong | Missed |")
print("|---|---|---|---|---|---|---|---|")
GOLD_DIR = ROOT / "data" / (sys.argv[1] if len(sys.argv) > 1 else "gold")
for gold_file in sorted(GOLD_DIR.glob("*.json")):
    gold = load_gold(str(gold_file))
    pdf = ROOT / "data" / "pdfs" / f"{gold['part']}.pdf"
    if not pdf.exists():
        print(f"| {gold['part']} | not downloaded | | | | | | |")
        continue
    predicted = [p for p in extract(str(pdf), gold["part"]) if p.page in gold["pages"]]
    s = evaluate(predicted, gold["parameters"])
    for k in total:
        total[k] += s[k]
    pages = ",".join(map(str, gold["pages"]))
    print(f"| {gold['part']} | {pages} | {s['gold']} | {s['correct']} | {s['precision']:.2f} | "
          f"{s['recall']:.2f} | {s['verified_but_wrong']} | {', '.join(s['missed']) or '-'} |")
print(f"| **Total** | | **{total['gold']}** | **{total['correct']}** | "
      f"**{total['correct'] / total['extracted']:.2f}** | **{total['correct'] / total['gold']:.2f}** | "
      f"**{total['verified_but_wrong']}** | |")
print(json.dumps(total), file=sys.stderr)
