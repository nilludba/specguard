"""Command line entry point: `specguard <command> ...`"""
import argparse
import json

from . import db
from .check import check_csv, report_markdown
from .evaluate import evaluate, load_gold
from .extract import extract
from .select import select


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="specguard", description="Datasheet limits -> database -> checks")
    ap.add_argument("--db", default="specguard.db", help="SQLite file (default: specguard.db)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("extract", help="read a datasheet PDF into the database")
    s.add_argument("pdf")
    s.add_argument("--part", required=True, help="part number, e.g. BSC014N06NS")
    s.add_argument("--llm", action="store_true",
                   help="use an LLM for pages the rules cannot read (needs ANTHROPIC_API_KEY)")

    s = sub.add_parser("query", help="show stored limits for a symbol")
    s.add_argument("symbol")
    s.add_argument("--part")

    s = sub.add_parser("check", help="check a CSV of measured values against the limits")
    s.add_argument("csv")

    s = sub.add_parser("select", help="find parts that meet worst-case limits")
    s.add_argument("constraints", nargs="+", help="e.g. 'V(BR)DSS>=40V' 'RDS(on)<=3mΩ'")

    s = sub.add_parser("eval", help="score extraction against a hand-labeled gold file")
    s.add_argument("pdf")
    s.add_argument("gold")

    args = ap.parse_args(argv)

    if args.cmd == "eval":
        gold = load_gold(args.gold)
        predicted = [p for p in extract(args.pdf, part="eval") if p.page in gold["pages"]]
        print(json.dumps(evaluate(predicted, gold["parameters"]), indent=2, ensure_ascii=False))
        return

    con = db.connect(args.db)
    if args.cmd == "extract":
        params = extract(args.pdf, args.part)
        if args.llm:
            from .llm import llm_fallback
            params += llm_fallback(args.pdf, args.part, params)
        db.save(con, args.part, params)
        review = [p for p in params if p.issues]
        print(f"{len(params)} parameters stored, {len(review)} need review")
        for p in review:
            print(f"  p.{p.page} {p.symbol}: {'; '.join(p.issues)}")
    elif args.cmd == "query":
        for r in db.find(con, args.symbol, args.part):
            print(f"{r['part']:14} {r['symbol']:10} min={r['min']} typ={r['typ']} max={r['max']} "
                  f"{r['base_unit']}  [{r['status']}]  {r['conditions']}")
    elif args.cmd == "select":
        found = select(con, args.constraints)
        print(f"{len(found)} part(s) meet all constraints (worst case: guaranteed min/max)")
        for f in found:
            print(f["part"])
            for text, r in f["matches"].items():
                val = r["min"] if ">=" in text else r["max"]
                flag = "" if r["status"] == "verified" else "  [needs review]"
                print(f"   {text:20} {val:.4g} {r['base_unit']} @ {r['conditions'] or '-'} (p.{r['page']}){flag}")
    elif args.cmd == "check":
        print(report_markdown(check_csv(con, args.csv)))


if __name__ == "__main__":
    main()
